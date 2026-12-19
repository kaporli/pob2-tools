"""Audit typed-hit/4: character modifiers from passives and gear in the connected hit.

1. Regression: every modeled level and part with no nodes and no items must equal typed-hit/3,
   except levels and parts refused as "skill damage conversion unmodeled" (counted).
2. Scenarios: a fixed set of node and item scenarios built from the real passive and gear
   snapshots (one scenario per modeled stat, plus a combined one) on one attack and one spell.
   Each is recomputed here from stat ids and PoB's formulas without the catalog row tables,
   and must equal the engine exactly (hit chance, crit chance, crit multiplier, per-type damage).
   The set is pinned to the stat list of the old hand table (PINNED: the tables below): its passive rows
   are read through a pinned passives index, so these records reproduce the earlier digests. The independent
   recomputation covers only that stat set.
2b. Lexicon scenarios: one scenario per tree stat the client lexicon reads that is not in PINNED (a node
   carrying it, an attack and a spell), run on the engine with the full lexicon. The result must equal the
   recomputation over the pinned stats of the node (a lexicon-only row may not change the hit), and every
   row and refusal of the node must be applied, unapplied (with its reason) or refused. Its records have
   their own digest.
3. --pob-hits FILE: PoB 0.23.1 end-to-end scenarios (runs/hit-excerpt/pob_hits.json format: a
   {"scenarios": [...]} document). Each scenario is mapped to client data (skill from
   pob_skill_data.skill_id, supports by name, weapon base by fingerprint, mods by id and roll),
   run as typed-hit/4 and compared with pob.hit:
   * hit_chance: AccuracyHitChance, exact. The base accuracy is back-solved so the engine's final
     accuracy equals PoB's Accuracy (PoB adds level and attribute accuracy we do not model).
   * crit_chance_base: PreEffectiveCritChance, exact at 2 places. crit_chance: CritChance (after the
     hit check) within 1e-8. crit_multiplier: CritMultiplier within 1e-9.
   * <type>_hit_min_max: <Type>StoredHitMin/Max, the non-crit hit after modifiers and before enemy
     mitigation, which is what Breakdown.ranges holds. Each end within 1/2 (PoB rounds to integers).
   * speed: Speed. Attacks within 0.01 per second (PoB rounds the base and final attack rate to 2
     places; the engine keeps the exact base time unless local speed applies), spells within 1e-5
     relative.
   Quality scenarios are skipped. Unmappable scenarios are reported "unmapped". Exit status 1 on
   any mismatch, refusal or unmapped scenario not named in --allow (PoB-version drift only).
"""
import argparse
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

import lexicon_targets
from pob2opt.catalog import action_profiles, client_constants, gear, passives, skill_conversions, skill_costs, skill_timing, typed_v3
from pob2opt.catalog.implicits import weapon_ranges
from pob2opt.combat import modifiers
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash

ACCURACY, EVASION, ARMOUR, RESIST = 700, 1000, 300, 25  # scenario inputs, not game data
TYPES = ("physical", "fire", "cold", "lightning", "chaos")
_E = ("fire", "cold", "lightning")
# Independent stat tables: stat id -> (damage types or None, needs). INC only.
DAMAGE = {
    "damage_+%": (None, ()), "physical_damage_+%": (("physical",), ()), "fire_damage_+%": (("fire",), ()),
    "cold_damage_+%": (("cold",), ()), "lightning_damage_+%": (("lightning",), ()),
    "chaos_damage_+%": (("chaos",), ()), "elemental_damage_+%": (_E, ()),
    "attack_damage_+%": (None, ("attack",)), "spell_damage_+%": (None, ("spell",)),
    "melee_damage_+%": (None, ("melee",)), "projectile_damage_+%": (None, ("projectile",)),
    "area_damage_+%": (None, ("area",)), "attack_area_damage_+%": (None, ("attack", "area")),
    "spell_area_damage_+%": (None, ("spell", "area")),
    "physical_attack_damage_+%": (("physical",), ("attack",)), "cold_attack_damage_+%": (("cold",), ("attack",)),
    "elemental_damage_with_attack_skills_+%": (_E, ("kw_attack",)),
}
# stat id -> (bucket, needs). Crit multiplier rows are INC in the catalog (PoB parse), see typed-hit-4.md.
OTHER = {
    "critical_strike_chance_+%": ("crit_inc", ()), "spell_critical_strike_chance_+%": ("crit_inc", ("spell",)),
    "base_critical_strike_multiplier_+": ("mult_inc", ()),
    "attack_critical_strike_multiplier_+": ("mult_inc", ("attack",)),
    "base_spell_critical_strike_multiplier_+": ("mult_inc", ("spell",)),
    "accuracy_rating_+%": ("acc_inc", ("attack",)), "accuracy_rating": ("acc_base", ("attack",)),
    "attack_speed_+%": ("speed", ("attack",)), "base_cast_speed_+%": ("speed", ("cast",)),
    "skill_speed_+%": ("speed", ()),
}
LOCAL = {"local_physical_damage_+%": "phys_inc", "local_critical_strike_chance": "crit_bp",
         "local_critical_strike_chance_+%": "crit_inc", "local_attack_speed_+%": "speed_inc",
         "local_accuracy_rating": "accuracy"}
LOCAL.update({f"local_{end}_added_{t}_damage": f"{end}_{t}" for t in TYPES for end in ("minimum", "maximum")})
ATTRIBUTES = frozenset({"base_strength", "base_dexterity", "base_intelligence", "base_strength_and_dexterity",
                        "base_strength_and_intelligence", "base_dexterity_and_intelligence", "base_all_attributes",
                        "additional_all_attributes", "additional_strength", "additional_dexterity",
                        "additional_intelligence", "strength_+%", "dexterity_+%", "intelligence_+%"})
# The stat list of the old hand table (typed-hit/4 scope): the stats the pinned audit applies.
PINNED = frozenset(DAMAGE) | frozenset(OTHER) | ATTRIBUTES
CLIENT_CLASS = {"Staff": "Warstaff"}
NON_WEAPON_SLOTS = ("Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt")


def half_up(x, places=0):
    n = Fraction(x) * 10**places
    return Fraction((2 * n.numerator + n.denominator) // (2 * n.denominator), 10**places)


def hit_pct(accuracy, evasion):
    if accuracy < 0:
        return 5
    raw = Fraction(accuracy * 5, 4) / (accuracy + Fraction(evasion * 3, 10)) * 100
    return max(min(int(half_up(raw)), 100), 5)


def mitigate(kind, amount, enemy):
    """Armour on physical (capped at 3/4), listed resistances on the rest."""
    if kind == "physical":
        if not amount:
            return amount
        return amount * (1 - min(Fraction(3, 4), Fraction(enemy["armour"]) / (enemy["armour"] + 10 * amount)))
    return amount * (100 - enemy["resistances"].get(kind, 0)) / 100


def make_world(costs, profiles, data, pas, gears):
    """Plain lookups over the snapshots the engine reads."""
    return {
        "tags": {p["effect_id"]: set(p["tags"]) for p in profiles["profiles"]},
        "levels": {(r["effect_id"], r["level"]): r for r in data["levels"]},
        "crit": {(r["effect_id"], r["level"], r["part"]): r for r in data["crit"]},
        "weapons": {w["base_id"]: w for w in data["weapons"]},
        "implicits": {m["mod_row"]: m for m in data["implicits"]},
        "classes": {r["effect_id"]: {x["class_id"] for x in r["allowed"]} for r in data["requirements"]},
        "nodes": {n["graph_id"]: n for n in pas["nodes"]},
        "mods": {m["id"]: m for m in gears["mods"]},
        "supports": {(e["effect_id"], e["level"]) for e in data["supports"]},
        "weapon_names": {},
        "rate": {(r["effect_id"], r["level"]): any(c["type_id"] == "ManaPerMinute" for c in r["components"])
                 for r in costs["levels"]},
    }


def context(tags):
    """Needs a skill satisfies, from its types (PoB CalcActiveSkill 566-648)."""
    attack = "Attack" in tags
    have = {"attack"} if attack else {"cast"} | ({"spell"} if "Spell" in tags else set())
    if "Melee" in tags:
        have.add("melee")
    elif "Projectile" in tags:
        have.add("projectile")
    if "Area" in tags:
        have.add("area")
    if attack:
        have.add("kw_attack")
    return attack, have


def item_rolls(world, item):
    """[(stat, value)] of a worn item at its chosen rolls."""
    out = []
    for mod in item["mods"]:
        entry = world["mods"][mod["mod_id"]]
        out += [(stat, v) for (stat, _), v in zip(entry["stats"], mod["values"])]
    return out


# Item.lua 2543-2552: on a weapon these unflagged global mods apply to attacks with that weapon only.
WEAPON_CONDITION = frozenset({"base_critical_strike_multiplier_+", "accuracy_rating", "accuracy_rating_+%"})


def worn_weapon(world, scn):
    """The worn item in a weapon slot whose base is a weapon, or None."""
    found = [i for i in scn["items"] if i["slot"] in gear.WEAPON_SLOTS and i["base_id"] in world["weapons"]]
    return found[0] if found else None


def expect(world, scn):
    """Expected hit values from stat ids and PoB's formulas. Returns a dict of exact values."""
    eid, level = scn["skill"], scn["level"]
    attack, have = context(world["tags"][eid])
    stats = [s for g in scn["nodes"] for s in world["nodes"][g]["stats"]]
    local = Counter()
    weapon_id = scn.get("weapon_id")
    held = worn_weapon(world, scn)
    stats = [(s, v, False) for s, v in stats]
    for item in scn["items"]:
        for stat, v in item_rolls(world, item):
            if stat not in DAMAGE and stat not in OTHER and stat not in LOCAL and stat not in ATTRIBUTES:
                raise ValueError(f"unlisted stat {stat} on worn item {item['slot']}")
            if item is held and stat in LOCAL:
                local[LOCAL[stat]] += v
            else:
                stats.append((stat, v, item is held and stat in WEAPON_CONDITION))
    if held:
        weapon_id = held["base_id"]
    inc = {t: 0 for t in TYPES}
    other = Counter()
    applied = []
    for stat, value, conditional in stats:
        if stat in DAMAGE:
            types, needs = DAMAGE[stat]
            if set(needs) <= have:
                applied.append(value)
                for t in (types or TYPES):
                    inc[t] += value
        elif stat in OTHER:
            bucket, needs = OTHER[stat]
            if set(needs) | ({"attack"} if conditional else set()) <= have:
                applied.append(value)
                other[bucket] += value
    if attack:
        other["acc_base"] += local["accuracy"]
        if local["accuracy"]:
            applied.append(local["accuracy"])
    lv = world["levels"][eid, level]
    if attack:
        w = world["weapons"][weapon_id]
        base = {t: tuple(map(Fraction, p)) for t, p in weapon_ranges(w, world["implicits"]).items()}
        kept = {}  # Item.lua 2515-2530, also for a weapon without mods
        for t in TYPES:
            lo, hi = base.get(t, (0, 0))
            lo, hi = lo + local[f"minimum_{t}"], hi + local[f"maximum_{t}"]
            if t == "physical":
                f = Fraction(100 + local["phys_inc"], 100)
                lo, hi = half_up(lo * f), half_up(hi * f)
            if lo > 0 and hi > 0:
                kept[t] = (lo, hi)
        base = kept
        mult = Fraction(lv["multiplier_bp"], 10000)
    else:
        base = {t: (Fraction(a), Fraction(b)) for t, (a, b) in lv["spell"].items()}
        mult = Fraction(lv["multiplier_bp"], 10000)
    ranges = {t: (lo * mult * (100 + inc[t]) / 100, hi * mult * (100 + inc[t]) / 100) for t, (lo, hi) in base.items()}
    row = world["crit"][eid, level, scn.get("part", 1)]
    own = row["crit_raw"]
    if attack:
        crit = Fraction(own, 100) if own is not None else Fraction(w["crit_raw"], 100)
        if own is None and held:
            crit = half_up((crit + Fraction(local["crit_bp"], 100)) * Fraction(100 + local["crit_inc"], 100), 2)
        hit = hit_pct(((scn["accuracy"] + other["acc_base"]) * (100 + other["acc_inc"])) // 100,
                      scn["enemy"]["evasion"])
    else:
        crit, hit = Fraction(own or 0, 100), 100
    crit = min(max(half_up(crit * (100 + other["crit_inc"]) / 100, 2), Fraction(0)), Fraction(100))
    multiplier = 1 + max(half_up(Fraction(100 + other["mult_inc"], 100) * 1, 2), Fraction(0))  # PoB 4223, 4232
    h = Fraction(hit, 100)
    c = crit / 100 * h
    mean = {t: (lo + hi) / 2 for t, (lo, hi) in ranges.items()}
    before = {t: h * (1 - c + c * multiplier) * m for t, m in mean.items()}
    after = {t: h * ((1 - c) * mitigate(t, m, scn["enemy"]) + c * mitigate(t, m * multiplier, scn["enemy"]))
             for t, m in mean.items()}
    return {"hit": hit, "crit": crit, "multiplier": multiplier, "ranges": ranges, "before": before,
            "after": after, "applied": sorted(applied), "refused": {
                (f"passive:{g}", s) for g in scn["nodes"] for s, _ in world["nodes"][g]["stats"]
                if s not in DAMAGE and s not in OTHER and s not in ATTRIBUTES}}


def enemy_of(spec):
    return Enemy(armour=spec["armour"], evasion=spec["evasion"],
                 resistances=tuple(sorted((t, v) for t, v in spec["resistances"].items())))


def request(world, scn):
    return HitRequest(0, scn["skill"], scn["level"], "target", part=scn.get("part", 1),
                      drain_during_action=world["rate"][scn["skill"], scn["level"]],
                      accuracy=scn["accuracy"] if "Attack" in world["tags"][scn["skill"]] else None,
                      enemy=enemy_of(scn["enemy"]), nodes=tuple(scn["nodes"]), items=tuple(scn["items"]))


def run(engine, world, scn):
    weapon = scn.get("weapon_id") if "Attack" in world["tags"][scn["skill"]] else None
    return engine.run(Actor(100000), [Target("target", 10**12)], [request(world, scn)], 120000000,
                      weapon_id=weapon)


def compare(world, engine, scn):
    """Engine against the independent recomputation. Raises on any difference; returns a record."""
    out = run(engine, world, scn)
    if not out.result:
        raise ValueError(f"engine refused scenario {scn['name']}: {out.gaps}")
    b, want = out.hits[0].breakdown, expect(world, scn)
    got = {"hit": b.hit_pct, "crit": b.base_crit_pct, "multiplier": b.crit_multiplier,
           "before": dict(b.before), "after": dict(b.after),
           "ranges": {k: (lo, hi) for k, lo, hi in b.ranges}}
    if (got["hit"], got["crit"], got["multiplier"], got["before"], got["after"]) != (
            want["hit"], want["crit"], want["multiplier"], want["before"], want["after"]):
        raise ValueError(f"scenario {scn['name']} differs from the independent recomputation")
    if {k: (lo + hi) / 2 for k, (lo, hi) in got["ranges"].items()} != {
            k: (lo + hi) / 2 for k, (lo, hi) in want["ranges"].items()}:
        raise ValueError(f"scenario {scn['name']}: scaled ranges differ")
    if sorted(v for _, _, _, v in b.applied) != want["applied"]:
        raise ValueError(f"scenario {scn['name']}: applied rows differ: engine "
                         f"{sorted(v for _, _, _, v in b.applied)} vs {want['applied']}")
    missing = want["refused"] - {(s, st) for s, st, _ in b.refused}
    if missing:
        raise ValueError(f"scenario {scn['name']}: stats silently dropped {sorted(missing)}")
    return [scn["name"], str(want["hit"]), str(want["crit"]), str(sum(want["after"].values()))]


class Skip(Exception):
    """Scenario deliberately not compared."""


class Unmapped(Exception):
    """Scenario inputs that cannot be mapped to client data."""


TOL_CRIT = 1e-8        # PoB doubles
TOL_MULT = 1e-9
TOL_ATTACK_SPEED = 0.01  # PoB rounds the base rate and the final rate to 2 places
TOL_CAST_SPEED = 1e-5    # engine time is ceiled to a microsecond
TOL_DAMAGE = Fraction(1, 2)  # PoB rounds each end to an integer
_ROMAN = {"I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"}


def support_id(world, name, maps):
    """Client effect id of a PoB support name: 'Deep Cuts I' -> SupportDeepCutsPlayer, or --support-map."""
    if name in maps.get("support", {}):
        return maps["support"][name]
    words = [w for w in name.replace("'", "").split() if w not in _ROMAN]
    cand = "Support" + "".join(w[:1].upper() + w[1:] for w in words) + "Player"
    if any(k[0] == cand for k in world["supports"]):
        return cand
    raise Unmapped(f"support {name!r}: no client effect {cand}")


def roll_values(entry, lines):
    """Client integer values for a PoB mod roll. lines: PoB values per line, e.g. [[4, 7]] or [[1.38]].

    A displayed value maps to the client value directly or x100 (hundredths), whichever lies in the
    client range. A fixed-range stat (min == max) missing from the PoB values takes its fixed value.
    """
    vals = [v for line in lines for v in line]
    stats = entry["stats"]
    out = []
    for n, (stat, (lo, hi)) in enumerate(stats):
        if lo == hi and len(vals) < len(stats) - n:
            out.append(lo)
            continue
        if not vals:
            raise Unmapped(f"mod {entry['id']}: fewer PoB values than stats")
        v = vals.pop(0)
        for k in (1, 100):
            c = v * k
            if c == int(c) and lo <= int(c) <= hi:
                out.append(int(c))
                break
        else:
            raise Unmapped(f"mod {entry['id']}: roll {v} outside client range {lo}..{hi}")
    if vals:
        raise Unmapped(f"mod {entry['id']}: more PoB values than stats")
    return out


def match_weapon(world, scn, weapon_item, maps):
    """Client base id of a worn attack weapon, fingerprinted by class, damage, rate and crit.

    The PoB name has no client counterpart, so each plain base of the PoB weapon type is tried with
    the item's mods and must reproduce PoB's weapon block. Returns (base_id, candidates).
    """
    name = weapon_item["base"]
    if name in maps.get("weapon", {}):
        return maps["weapon"][name], 1
    if name in world["weapon_names"]:
        return world["weapon_names"][name], 1
    pw = scn["pob"].get("weapon")
    if not pw:
        raise Unmapped(f"weapon {name!r}: PoB reports no weapon block, use --weapon-map")
    found, near = [], []
    want = {t: (pw.get(f"{t.capitalize()}Min", 0), pw.get(f"{t.capitalize()}Max", 0)) for t in TYPES
            if pw.get(f"{t.capitalize()}Min", 0) or pw.get(f"{t.capitalize()}Max", 0)}
    for w in world["weapons"].values():
        if w["class_id"] != pw["type"]:
            continue
        item = {"slot": weapon_item["slot"], "base_id": w["base_id"],
                "mods": [{"mod_id": m["id"], "values": roll_values(world["mods"][m["id"]], m["values"])}
                         for m in weapon_item["mods"]]}
        block = gear.item_modifiers([item], world["mods"], list(world["weapons"].values()), scope="hit")["local"][item["slot"]]
        try:
            base = {t: tuple(p) for t, p in weapon_ranges(w, world["implicits"]).items()}
        except ValueError:
            continue
        got = modifiers.local_ranges(base, block)
        rate = float(Fraction(10**6, modifiers.local_rate_us(w["speed_us"], block)))
        crit = float(modifiers.local_crit(w["crit_raw"], block))
        if got == want and abs(rate - pw["AttackRate"]) <= 0.006 and abs(crit - pw["CritChance"]) < 1e-9:
            found.append(w["base_id"])
        dist = sum(abs(got.get(t, (0, 0))[i] - want.get(t, (0, 0))[i]) for t in TYPES for i in (0, 1))
        near.append((dist + 10 * abs(rate - pw["AttackRate"]) + abs(crit - pw["CritChance"]), w["base_id"],
                     got, round(rate, 3), crit, bool(w["implicit_rows"])))
    if not found:
        near.sort(key=lambda x: x[:2])
        shown = "; ".join(f"{c[1].rsplit('/', 1)[-1]} ranges {c[2]} rate {c[3]} crit {c[4]}"
                          f"{' (has implicit)' if c[5] else ''}" for c in near[:3])
        want_s = {k: v for k, v in pw.items() if k in ("AttackRate", "CritChance", "type") or k.endswith(("Min", "Max"))}
        raise Unmapped(f"weapon {name!r}: no client base of class {pw['type']} reproduces PoB's weapon block "
                       f"{want_s}; closest client: {shown}")
    world["weapon_names"][name] = found[0]
    return found[0], len(found)


def build_scenario(world, scn, maps):
    """Engine inputs for a PoB scenario, or raise Skip or Unmapped. Returns (kwargs, notes)."""
    if any(i.get("quality", 0) for i in scn["items"]):
        raise Skip("item quality is not modeled")
    data = scn["pob_skill_data"]
    eid = maps.get("skill", {}).get(scn["skill"], data["skill_id"])
    level = scn["skill_level"]
    if (eid, level) not in world["levels"]:
        raise Unmapped(f"skill {scn['skill']!r}: no client effect {eid} level {level}")
    attack = "Attack" in world["tags"][eid]
    if attack != (scn["pob"]["kind"] == "attack"):
        raise Unmapped(f"skill {eid}: PoB kind {scn['pob']['kind']} differs from client tags")
    notes, items, weapon_id = [], [], None
    for it in scn["items"]:
        base = it["base"]
        if it["slot"] in gear.WEAPON_SLOTS and attack:
            base, n = match_weapon(world, scn, it, maps)
            weapon_id = base
            notes.append(f"weapon {it['base']} -> {base.rsplit('/', 1)[-1]} ({n} candidate{'s' * (n > 1)})")
        try:
            mods = [{"mod_id": m["id"], "values": roll_values(world["mods"][m["id"]], m["values"])}
                    for m in it["mods"]]
        except KeyError as exc:
            raise Unmapped(f"unknown client mod {exc}") from None
        items.append({"slot": it["slot"], "base_id": base, "mods": mods})
    supports = []
    for name in scn["supports"]:
        level = next(e["level"] for e in data["effect_list"] if e["name"] == name)
        sid = support_id(world, name, maps)
        if (sid, level) not in world["supports"]:
            raise Unmapped(f"support {sid} level {level} not in the client catalog")
        supports.append((sid, level))
    en = scn["pob"]["enemy"]
    enemy = Enemy(armour=en["Armour"], evasion=en["Evasion"],
                  resistances=tuple((t, en[f"{n}Resist"]) for t, n in
                                    (("fire", "Fire"), ("cold", "Cold"), ("lightning", "Lightning"),
                                     ("chaos", "Chaos")) if en[f"{n}Resist"]))
    return {"skill": eid, "level": scn["skill_level"], "weapon_id": weapon_id if attack else None,
            "nodes": tuple(scn["nodes"]), "items": tuple(items), "supports": tuple(supports),
            "enemy": enemy}, notes


def solve_accuracy(world, engine, args, target):
    """Base accuracy that makes the engine's final accuracy equal PoB's, given the applied rows."""
    probe = run_args(world, engine, args, 0)
    rows = probe.hits[0].breakdown.applied if probe.result else ()
    base = sum(v for _, n, k, v in rows if n == "Accuracy" and k == "BASE")
    inc = sum(v for _, n, k, v in rows if n == "Accuracy" and k == "INC")
    return -(-target * 100 // (100 + inc)) - base


def run_args(world, engine, args, accuracy):
    req = HitRequest(0, args["skill"], args["level"], "target", drain_during_action=world["rate"][
        args["skill"], args["level"]], accuracy=accuracy if "Attack" in world["tags"][args["skill"]] else None,
        enemy=args["enemy"], nodes=args["nodes"], items=args["items"], supports=args["supports"])
    return engine.run(Actor(100000), [Target("target", 10**12)], [req], 120000000, weapon_id=args["weapon_id"])


def two_places(x):
    n = round(x * 100)
    if abs(x * 100 - n) > 1e-6:
        raise ValueError(f"{x} has more than 2 decimals")
    return Fraction(n, 100)


def timing_evidence(world, engine, args, scn, duration):
    """Engine and PoB attack-time inputs side by side (PoB: 1 / (1 / rate + addl) / mult)."""
    key = args["skill"], args["level"]
    row = engine._timed._timing[key]
    sd = scn["pob_skill_data"].get("skill_data") or {}
    return (f"engine time {duration} us, attack_time_raw {row['attack_time_raw']}, "
            f"attack_speed_multiplier_raw {row['attack_speed_multiplier_raw']}, offset_ms "
            f"{engine._meta[key]['offset_ms']}; PoB attackSpeedMultiplier {sd.get('attackSpeedMultiplier')}, "
            f"additionalAttackTime {sd.get('additionalAttackTime')}, weapon rate "
            f"{(scn['pob'].get('weapon') or {}).get('AttackRate')}, PoB time {scn['pob']['hit'].get('Time')}")


def compare_scenario(world, engine, scn, maps):
    """One PoB scenario against the engine: {"name", "status", "fields", "notes", "evidence"}."""
    out = {"name": scn["name"], "fields": [], "notes": [], "evidence": []}
    try:
        args, out["notes"] = build_scenario(world, scn, maps)
    except Skip as exc:
        return {**out, "status": "skipped", "notes": [str(exc)]}
    except Unmapped as exc:
        return {**out, "status": "unmapped", "notes": [str(exc)]}
    hit = scn["pob"]["hit"]
    attack = scn["pob"]["kind"] == "attack"
    res = run_args(world, engine, args, solve_accuracy(world, engine, args, int(hit["Accuracy"])) if attack else None)
    if not res.result:
        return {**out, "status": "refused", "notes": out["notes"] + list(res.gaps)}
    b = res.hits[0].breakdown
    duration = res.timed.bindings[0].duration_us
    f = out["fields"]
    f.append(("hit_chance", hit.get("AccuracyHitChance", hit["HitChance"]), b.hit_pct,
              hit.get("AccuracyHitChance", hit["HitChance"]) == b.hit_pct))
    f.append(("crit_chance_base", hit["PreEffectiveCritChance"], float(b.base_crit_pct),
              two_places(hit["PreEffectiveCritChance"]) == b.base_crit_pct))
    f.append(("crit_chance", hit["CritChance"], float(b.crit_pct), abs(hit["CritChance"] - float(b.crit_pct)) <= TOL_CRIT))
    if hit["PreEffectiveCritChance"]:  # PoB reports multiplier 0 for a hit that cannot crit (4016-4023)
        f.append(("crit_multiplier", hit["CritMultiplier"], float(b.crit_multiplier),
                  abs(hit["CritMultiplier"] - float(b.crit_multiplier)) <= TOL_MULT))
    speed = 10**6 / duration
    tol = TOL_ATTACK_SPEED if attack else TOL_CAST_SPEED * hit["Speed"]
    f.append(("speed", hit["Speed"], speed, abs(hit["Speed"] - speed) <= tol))
    ranges = {k: (lo, hi) for k, lo, hi in b.ranges}
    for t in TYPES:
        name = t.capitalize()
        want = (Fraction(hit.get(f"{name}StoredHitMin", 0)), Fraction(hit.get(f"{name}StoredHitMax", 0)))
        got = ranges.get(t, (Fraction(0), Fraction(0)))
        if want != (0, 0) or got != (0, 0):
            f.append((f"{t}_hit_min_max", [float(x) for x in want], [float(x) for x in got],
                      all(abs(a - c) <= TOL_DAMAGE for a, c in zip(want, got))))
    bad = [x for x in f if not x[3]]
    out["status"] = "mismatch" if bad else "ok"
    if bad:
        lv = world["levels"][args["skill"], args["level"]]
        out["evidence"] = [
            f"engine multiplier {lv['multiplier_bp'] / 10000} vs PoB baseMultiplier "
            f"{scn['pob_skill_data'].get('level_data', {}).get('baseMultiplier')}",
            "PoB base before modifiers: " + ", ".join(
                f"{t} {hit[f'{t.capitalize()}MinBase']}..{hit[f'{t.capitalize()}MaxBase']}" for t in TYPES
                if hit.get(f"{t.capitalize()}MaxBase")),
            f"PoB weapon: {scn['pob'].get('weapon')}",
            f"PoB Accuracy {hit['Accuracy']}, evasion {scn['pob']['enemy']['Evasion']}",
            f"engine refused: {list(b.refused)}",
            f"engine unapplied: {[u[:2] + (u[4],) for u in b.unapplied]}",
            f"engine applied: {[a[:2] for a in b.applied]}",
            f"engine timing: {timing_evidence(world, engine, args, scn, duration)}"]
    return out


def compare_pob(world, engine, doc, maps=None, allow=()):
    """Compare every scenario of a pob_hits document. Returns (results, failed names)."""
    maps = maps or {}
    results = []
    for scn in doc["scenarios"]:
        res = compare_scenario(world, engine, scn, maps)
        if res["status"] in ("mismatch", "refused", "unmapped") and res["name"] in allow:
            res["status"] = "allowed:" + res["status"]
        results.append(res)
    failed = [r["name"] for r in results if r["status"] in ("mismatch", "refused", "unmapped")]
    return results, failed


def hit_coverage(world, engine, doc, maps):
    """{target stat: [(scenario, class, reason)]} for the targets of a PoB scenario document (lexicon_targets)."""
    cov = {}
    for scn in doc["scenarios"]:
        targets = scn.get("targets", [])
        try:
            args, _ = build_scenario(world, scn, maps)
        except Skip:
            for t in targets:
                cov.setdefault(t, []).append((scn["name"], "not run", ""))
            continue
        except Unmapped:
            # A weapon base the client does not reproduce: the rows do not depend on which base of the class is worn.
            kinds = {i["base"]: scn["pob"]["weapon"]["type"] for i in scn["items"]
                     if i["slot"] in gear.WEAPON_SLOTS and scn["pob"].get("weapon")}
            # PoB's quarterstaff type Staff is the client class Warstaff.
            plain = {b: next((w["base_id"] for w in world["weapons"].values() if w["class_id"] == CLIENT_CLASS.get(k, k)), None)
                     for b, k in kinds.items()}
            args = None
            if all(plain.values()):
                try:
                    args, _ = build_scenario(world, scn, {**maps, "weapon": {**maps.get("weapon", {}), **plain}})
                except (Skip, Unmapped):
                    pass
            if args is None:
                for t in targets:
                    cov.setdefault(t, []).append((scn["name"], "not run", ""))
                continue
        char = modifiers.collect(engine._passives, engine._gear, engine._weapon_rows, args["nodes"], args["items"])
        tags = world["tags"][args["skill"]]
        slots = [i["slot"] for i in args["items"] if i["slot"] in gear.WEAPON_SLOTS]
        # typed-hit/6: the engine's weapon flags for the scenario (None before /6).
        flags = engine.weapon_flags(engine._weapons.get((args["weapon_id"],)), "Attack" in tags)

        def outcome(row):
            try:
                b = modifiers.bucket([row], tags, "Attack" in tags, weapon_slots=slots, weapon_flags=flags)
            except ValueError as exc:
                return "unapplied", str(exc)
            return ("applied", "") if b.applied else ("unapplied", b.unapplied[0][4])

        for t in targets:
            cov.setdefault(t, []).append((scn["name"], *lexicon_targets.status(char.rows, char.refused, t, outcome)))
    return cov


def report_coverage(world, engine, doc, maps, targets_path):
    targets = lexicon_targets.load_targets(targets_path)
    lexicon_targets.summarize("hit", hit_coverage(world, engine, doc, maps), targets)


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


def parse_maps(args):
    maps = {"weapon": {}, "support": {}, "skill": {}}
    for kind in maps:
        for item in getattr(args, f"{kind}_map") or []:
            name, _, value = item.partition("=")
            maps[kind][name] = value
    return maps


def weapon_options(world, eid):
    """Plain weapon bases (no implicits) of the classes a skill allows, in class then data order."""
    bad = ("Crossbow", "Talisman", "TrapTool", "FishingRod")
    return [w["base_id"] for k in sorted(world["classes"][eid]) for w in world["weapons"].values()
            if w["class_id"] == k and w["class_id"] not in bad and "Dev" not in w["base_id"]
            and not w["implicit_rows"] and w["damage_min"]]


def pick(world, engine, attack):
    """First modeled level of an attack (with a plain weapon) or a spell, as (eid, level, weapon_id)."""
    for (eid, level), lv in sorted(world["levels"].items()):
        if ("Attack" in world["tags"][eid]) != attack or lv["additional_sets"] or "Hit" not in world["tags"][eid]:
            continue
        options = [None]
        if attack:
            options = weapon_options(world, eid)
        for weapon in options[:1]:
            scn = {"name": "probe", "skill": eid, "level": level, "weapon_id": weapon, "nodes": [], "items": [],
                   "accuracy": ACCURACY, "enemy": {"armour": ARMOUR, "evasion": EVASION,
                                                   "resistances": {t: RESIST for t in _E}}}
            if run(engine, world, scn).result and (not attack or weapon):
                return eid, level, weapon
    raise ValueError("no modeled skill to audit")


def scenarios(world, eid, level, weapon):
    """One scenario per modeled stat (node or item mod at its top roll), plus a combined one."""
    enemy = {"armour": ARMOUR, "evasion": EVASION, "resistances": {t: RESIST for t in _E}}
    base = {"skill": eid, "level": level, "weapon_id": weapon, "accuracy": ACCURACY, "enemy": enemy}
    out, chosen, worn = [], {}, {}
    for g in sorted(world["nodes"]):
        for stat, _ in world["nodes"][g]["stats"]:
            if stat in DAMAGE or stat in OTHER or stat in ATTRIBUTES:
                chosen.setdefault(stat, g)
    for stat, g in sorted(chosen.items()):
        out.append({**base, "name": f"node:{stat}", "nodes": [g], "items": []})
    for mid in sorted(world["mods"]):
        entry = world["mods"][mid]
        stats = [s for s, _ in entry["stats"]]
        if entry["granted"] or not stats or not all(s in DAMAGE or s in OTHER or s in LOCAL for s in stats):
            continue
        key = tuple(sorted(stats))
        if key in worn:
            continue
        slot = "Weapon 1" if any(s in LOCAL for s in stats) else "Ring 1"
        item = {"slot": slot, "base_id": weapon if slot == "Weapon 1" else "ring",
                "mods": [{"mod_id": mid, "values": [hi for _, (lo, hi) in entry["stats"]]}]}
        if slot == "Weapon 1" and not weapon:
            continue
        worn[key] = item
        out.append({**base, "name": f"item:{mid}", "nodes": [], "items": [item]})
    # Combined: every chosen node, the local mods on one weapon, the global mods spread over slots.
    weapon_mods, slots = [], {s: [] for s in NON_WEAPON_SLOTS}
    seen = {s: set() for s in slots}
    for n, item in enumerate(worn.values()):
        if item["slot"] == "Weapon 1":
            weapon_mods += [m for m in item["mods"] if m["mod_id"] not in {x["mod_id"] for x in weapon_mods}]
        else:
            slot = NON_WEAPON_SLOTS[n % len(NON_WEAPON_SLOTS)]
            if item["mods"][0]["mod_id"] not in seen[slot]:
                seen[slot].add(item["mods"][0]["mod_id"])
                slots[slot] += item["mods"]
    items = [{"slot": s, "base_id": "ring", "mods": m} for s, m in slots.items() if m]
    if weapon and weapon_mods:
        items.insert(0, {"slot": "Weapon 1", "base_id": weapon, "mods": weapon_mods})
    out.append({**base, "name": "combined", "nodes": sorted(set(chosen.values())), "items": items})
    return out


def audit(engine3, engine4, world, levels, kinds=(True, False)):
    """Regression and scenario checks. levels: [(eid, level, part, weapon_id)] to compare as typed-hit/3.

    kinds: audit an attack (True) and a spell (False) scenario set."""
    stats, records = Counter(), []
    enemy = Enemy(armour=ARMOUR, resistances=tuple((t, RESIST) for t in _E), evasion=EVASION)
    for eid, level, part, weapon in levels:
        req = HitRequest(0, eid, level, "target", part=part, accuracy=ACCURACY, enemy=enemy,
                         drain_during_action=world["rate"][eid, level])
        args = (Actor(100000), [Target("target", 10**12)], [req], 120000000)
        old, new = engine3.run(*args, weapon_id=weapon), engine4.run(*args, weapon_id=weapon)
        if new.gaps == ("skill damage conversion unmodeled",):
            stats["conversion_refused"] += 1
            continue
        if (old.status, old.gaps, old.result, old.hits) != (new.status, new.gaps, new.result, new.hits):
            raise ValueError(f"typed-hit/4 differs from typed-hit/3 at {eid} level {level} part {part}")
        stats["regression_modeled" if old.result else "regression_refused"] += 1
    for attack in kinds:
        eid, level, weapon = pick(world, engine4, attack)
        for scn in scenarios(world, eid, level, weapon):
            records.append(compare(world, engine4, scn))
            stats["attack" if attack else "spell"] += 1
    return stats, records


def lexicon_scenarios(world, index, eid, level, weapon):
    """One scenario per tree stat the lexicon reads and PINNED lacks: the first node (in id order) carrying it."""
    enemy = {"armour": ARMOUR, "evasion": EVASION, "resistances": {t: RESIST for t in _E}}
    base = {"skill": eid, "level": level, "weapon_id": weapon, "accuracy": ACCURACY, "enemy": enemy}
    chosen = {}
    for g in sorted(world["nodes"]):
        for stat, _ in world["nodes"][g]["stats"]:
            r = index.derived.get(stat)
            if stat not in PINNED and r and r["templates"]:
                chosen.setdefault(stat, g)
    return [{**base, "name": f"lexicon:{stat}", "nodes": [g], "items": []} for stat, g in sorted(chosen.items())]


def compare_lexicon(world, engine, index, scn):
    """A lexicon scenario: the engine's hit equals the recomputation over the pinned stats of the node, and every row
    and refusal of the node is accounted. Returns the record [name, hit, crit, after, outcomes]."""
    out = run(engine, world, scn)
    if not out.result:
        raise ValueError(f"engine refused scenario {scn['name']}: {out.gaps}")
    b, want = out.hits[0].breakdown, expect(world, scn)
    if (b.hit_pct, b.base_crit_pct, b.crit_multiplier, dict(b.before), dict(b.after)) != (
            want["hit"], want["crit"], want["multiplier"], want["before"], want["after"]):
        raise ValueError(f"scenario {scn['name']}: a lexicon row changed the hit")
    if sorted(v for _, _, _, v in b.applied) != want["applied"]:
        raise ValueError(f"scenario {scn['name']}: applied rows differ: engine "
                         f"{sorted(v for _, _, _, v in b.applied)} vs {want['applied']}")
    got = passives.node_modifiers(index, scn["nodes"])
    applied, unapplied = Counter(b.applied), {}
    for u in b.unapplied:
        unapplied.setdefault(u[:4], []).append(u[4])
    outcomes = []
    for r in got["rows"]:
        key = (r["source"], r["name"], r["kind"], r["value"])
        if applied[key]:
            applied[key] -= 1
            outcomes.append([r["stat"], r["name"], "applied"])
        elif unapplied.get(key):
            outcomes.append([r["stat"], r["name"], unapplied[key].pop(0)])
        else:
            raise ValueError(f"scenario {scn['name']}: row {key} is neither applied nor unapplied")
    for r in got["refusals"]:
        if (r["source"], r["stat"], r["reason"]) not in b.refused:
            raise ValueError(f"scenario {scn['name']}: refusal of {r['stat']} not reported")
        outcomes.append([r["stat"], None, "refused: " + r["reason"]])
    if any(applied.values()) or any(unapplied.values()):
        raise ValueError(f"scenario {scn['name']}: rows the node does not produce")
    return [scn["name"], str(want["hit"]), str(want["crit"]), str(sum(want["after"].values())), outcomes]


def audit_lexicon(engine, world, index, kinds=(True, False)):
    """Lexicon-only scenarios on an attack and a spell. Returns (counts, records)."""
    stats, records = Counter(), []
    for attack in kinds:
        eid, level, weapon = pick(world, engine, attack)
        for scn in lexicon_scenarios(world, index, eid, level, weapon):
            rec = compare_lexicon(world, engine, index, scn)
            records.append(rec)
            stats["attack" if attack else "spell"] += 1
            for _, name, outcome in rec[4]:
                stats["applied" if outcome == "applied" else "refused" if name is None else "unapplied"] += 1
    return stats, records


def check(args):
    constants = client_constants.capture_pinned(args.install, args.tools, args.constants_hash)
    inputs = []
    for module, digest in ((skill_costs, args.cost_hash), (skill_timing, args.timing_hash),
                           (action_profiles, args.profile_hash), (typed_v3, args.damage_hash)):
        inputs.extend((module.capture(args.install, args.tools), digest))
    pas = passives.capture(args.install, args.tools)
    gears = gear.capture(args.install, args.tools)
    costs, _, _, _, profiles, _, data, _ = inputs
    engine3 = DamageReplay(*inputs, constants=constants)
    conv = skill_conversions.capture(args.install, args.tools, schema=skill_conversions.SCHEMA)  # typed-hit/4 reads /1
    # The scenario audit reads the pinned stat list; the PoB scenarios and the lexicon group read the full lexicon.
    pinned = DamageReplay(*inputs, constants=constants, passives=(pas, args.passives_hash, PINNED),
                          gear=(gears, args.gear_hash), conversions=(conv, args.conversions_hash))
    engine4 = DamageReplay(*inputs, constants=constants, passives=(pas, args.passives_hash), gear=(gears, args.gear_hash),
                           conversions=(conv, args.conversions_hash))
    world = make_world(costs, profiles, data, pas, gears)
    levels = []
    for row in costs["levels"]:
        lv = world["levels"].get((row["effect_id"], row["level"]))
        if lv is None:
            continue
        options = weapon_options(world, row["effect_id"])
        weapon = options[0] if options else None
        levels += [(row["effect_id"], row["level"], p, weapon) for p in range(1, 2 + lv["additional_sets"])]
    stats, records = audit(engine3, pinned, world, levels)
    print(data["sources"]["steam_build"], len(records), dict(stats), content_hash(records))
    lex_stats, lex_records = audit_lexicon(engine4, world, passives.load(pas, args.passives_hash))
    print("lexicon scenarios", len(lex_records), dict(lex_stats), content_hash(lex_records))
    if args.pob_hits:
        allow = {n for chunk in args.allow or [] for n in chunk.split(",") if n}
        results, failed = compare_pob(world, engine4, json.loads(args.pob_hits.read_text(encoding="utf-8")),
                                      parse_maps(args), allow)
        report(results)
        if args.targets:
            report_coverage(world, engine4, json.loads(args.pob_hits.read_text(encoding="utf-8")), parse_maps(args),
                            args.targets)
        if failed:
            raise SystemExit(f"PoB scenario comparison failed: {failed}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("install", "tools"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--pob-hits", type=Path)
    parser.add_argument("--targets", type=Path, help="targets.json of the lexicon set: report coverage per target stat")
    parser.add_argument("--allow", action="append", help="comma list of scenario names classed as PoB drift")
    for kind in ("weapon", "support", "skill"):
        parser.add_argument(f"--{kind}-map", action="append", metavar="POB_NAME=CLIENT_ID")
    for key in ("cost", "timing", "profile", "damage", "passives", "gear", "conversions", "constants"):
        parser.add_argument("--" + key + "-hash", required=True)
    check(parser.parse_args())
