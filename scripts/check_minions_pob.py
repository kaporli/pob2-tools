"""Dev-only PoB 0.26.0 oracle for the minion model (#330): minion level, life, armour, evasion, resistances, the basic attack's ranges,
crit and speed, spirit reservation, duration and limit of several minion skills, alone and with player minion modifiers.

PoB runs headless (`pob2mcp.engine.Pob2Engine` on a PoB checkout, never the MCP server) through scripts/pob_minion_runner.lua. The
engine side is `combat.minions` on the client snapshot `docs/evidence/MINIONS/snapshot.json` and the client constants. PoB is the
oracle only; the engine reads the client. Every field is compared exactly unless a tolerance is stated. Writes the rows as JSON.

  python scripts/check_minions_pob.py --install <game> --tools <tools> --pob2-mcp ~/PycharmProjects/pob2-mcp \
      --pob-root <PoB checkout> --out docs/evidence/MINIONS/parity.json
"""
import argparse
import json
import sys
import tempfile
from fractions import Fraction
from functools import partial
from math import floor
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pob2-optimizer"))

from pob2opt.catalog import client_constants, minion_stats  # noqa: E402
from pob2opt.combat import minions as mn  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.combat.modifiers import rnd  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

RUNNER = ROOT / "scripts" / "pob_minion_runner.lua"
SNAPSHOT = ROOT / "docs" / "evidence" / "MINIONS" / "snapshot.json"
V = "Metadata/Monsters/"
SKILLS = {  # PoB gem name: (client skill id, client variety id)
    "Raise Zombie": ("RaiseZombiePlayer", V + "Zombies/PlayerSummoned/PlayerSummonedZombie_"),
    "Raging Spirits": ("RagingSpiritsPlayer", V + "RagingSpirit/RagingSpiritPlayerSummoned"),
    "Unearth": ("UnearthPlayer", V + "SkeletalConstruct/BoneConstructPlayerSummoned"),
    "Ravenous Swarm": ("RavenousSwarmPlayer", V + "Daemon/RavenousSwarmPlayer/RavenousSwarmPlayerSummoned"),
    "Wolf Pack": ("WolfPackPlayer", V + "Wolves/WolfCompanionPlayerSummoned"),
    "Rhoa Mount": ("RhoaMountPlayer", V + "RhoaPlayerSummoned/RhoaPlayerSummoned"),
    "Skeletal Frost Mage": ("SummonSkeletalFrostMagesPlayer", V + "Skeletons/PlayerSummoned/SkeletonFrostMagePlayerSummoned"),
    "Skeletal Storm Mage": ("SummonSkeletalStormMagesPlayer", V + "Skeletons/PlayerSummoned/SkeletonStormMagePlayerSummoned_"),
}
# PoB wording of a custom modifier and the parent stat the engine reads for it.
MODS = {
    "damage": ("Minions deal 50% increased Damage", "minion_damage_+%", 50),
    "physical": ("Minions deal 30% increased Physical Damage", "minion_physical_damage_+%", 30),
    "life": ("Minions have 30% increased maximum Life", "minion_maximum_life_+%", 30),
    "speed": ("Minions have 20% increased Attack Speed", "minion_attack_speed_+%", 20),
    "crit": ("Minions have 25% increased Critical Hit Chance", "minion_critical_strike_chance_+%", 25),
    "bonus": ("Minions have 40% increased Critical Damage Bonus", "minion_critical_strike_multiplier_+", 40),
    "elemental": ("Minions have +20% to all Elemental Resistances", "minion_elemental_resistance_%", 20),
    "chaos": ("Minions have +10% to Chaos Resistance", "minion_chaos_resistance_%", 10),
    "both": ("Minions have 20% increased Attack and Cast Speed", "minion_attack_and_cast_speed_+%", 20),
    "fire": ("Minions have +15% to Fire Resistance", "minion_fire_damage_resistance_%", 15),
    "cold": ("Minions have +25% to Cold Resistance", "minion_cold_damage_resistance_%", 25),
    "lightning": ("Minions have +35% to Lightning Resistance", "minion_lightning_damage_resistance_%", 35),
    "level": ("+2 to Level of all Minion Skills", "minion_skill_gem_level_+", 2),
    "efficiency": ("20% increased Reservation Efficiency of Minion Skills", "reservation_efficiency_+%_of_minion_skills", 20),
    "duration": ("20% increased Minion Duration", "base_minion_duration_+%", 20),
    "gain": ("Minions gain 20% of Physical Damage as Extra Cold Damage", "minion_physical_damage_%_to_gain_as_cold", 20),
}
SCENARIOS = (
    [(name, 10, ()) for name in SKILLS] + [("Raise Zombie", 1, ()), ("Raise Zombie", 20, ()), ("Raging Spirits", 1, ())]
    + [("Raise Zombie", 10, (m,)) for m in ("damage", "physical", "life", "speed", "both", "crit", "bonus", "elemental", "fire", "cold", "lightning", "chaos", "level", "duration")]
    + [("Raise Zombie", 10, ("damage", "physical", "life", "speed", "crit", "bonus", "elemental", "chaos", "level"))]
    + [("Raging Spirits", 10, ("efficiency",)), ("Raging Spirits", 10, ("gain", "life")), ("Unearth", 10, ("damage", "speed", "life")), ("Skeletal Storm Mage", 10, ("life",))]
)


def run_pob(variants, pob2_mcp, pob_root):
    sys.path.insert(0, str(Path(pob2_mcp).expanduser()))
    from pob2mcp.engine import Pob2Engine
    runner = RUNNER.resolve().as_posix()
    engine = Pob2Engine(str(Path(pob_root).resolve()))
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp, "in.json"), Path(tmp, "out.json")
        src.write_text(json.dumps({"variants": variants}), encoding="utf-8")
        engine.eval_lua(f'MINION_IN="{src.as_posix()}" MINION_OUT="{dst.as_posix()}" dofile("{runner}")')
        return json.loads(dst.read_text(encoding="utf-8"))["results"]


def variant(name, level, mods):
    text = "\n".join(MODS[m][0] for m in mods)
    return {"name": f"{name} L{level} " + ("+".join(mods) or "base"), "class": "Witch", "level": 90, "skill": name,
            "skill_level": level, "mods": text}


def close(a, b, tol=0):
    return abs(Fraction(a) - Fraction(b)) <= tol


def engine_side(data, rules, name, level, mods, enemy):
    skill_id, variety = SKILLS[name]
    skill = data.skill(skill_id)
    parent = [(MODS[m][1], MODS[m][2]) for m in mods]
    c = mn.collect(data, parent, skill.minion_type, skill.types)
    gem = level + c.get("gem_levels")
    lvl = mn.minion_level(data, gem)
    d = mn.defences(data, variety, lvl, rules, c)
    out = {"level": lvl, "life": d.life, "energy_shield": d.energy_shield, "armour": d.armour, "evasion": d.evasion,
           **{f"{n}_resist": v for n, v in d.resistances}}
    h = None
    if mn.attack_effect(data, variety) is not None:
        h = mn.hit(data, variety, lvl, c, enemy, rules, skill_conversions=mn.skill_conversions(data, skill_id),
                    more_damage=mn.skill_more(data, skill_id, gem))
        out["speed"] = Fraction(1_000_000, h.attack_us)
        out["crit_pct"] = h.crit_pct
        out["crit_multiplier"] = h.crit_multiplier
        for t, lo, hi in h.ranges:
            out[f"{t}_min"], out[f"{t}_max"] = lo, hi
        out["average_hit"] = sum(v for _, v in h.after)
    s = mn.summon(data, skill_id, gem, c)
    out["spirit"], out["duration"], out["limit"] = s.spirit, s.duration_us and Fraction(s.duration_us, 1_000_000), s.limit
    return out


def _late_hit(data, variety_id, level):
    """The base hit as PoB rounds it: only the level damage and the two ends."""
    v, row = data.variety(variety_id), data.levels[level]
    damage = floor(row.minion_damage) * Fraction(v.damage_multiplier, 100) * (1 if v.ignores_attack_speed else Fraction(v.attack_speed, 1000))
    return tuple(floor(damage * Fraction(100 + s, 100)) for s in (-v.damage_spread, v.damage_spread))


def known(data, variety, level, side):
    """{field: (PoB's value, reason)}: differences where the client's code decides against PoB. A difference counts as known only when PoB
    gives this value. `side()` gives the engine's fields; it is asked again with PoB's rounding of the base hit."""
    v, row = data.variety(variety), data.levels[level]
    with mock.patch.object(mn, "base_hit", _late_hit):
        late = {f: x for f, x in side().items() if f == "average_hit" or f.endswith(("_min", "_max"))}
    why = "PoB multiplies the level table's value by the type's percent; the client adds the type's ratio on top (0x282b440, 0x282b0f0)"
    total = row.ally_life * v.life_multiplier // 100
    shield = rnd(Fraction(total * int(v.es_from_life * data.base.energy_shield_share / 100), 100))
    split = "PoB rounds the Energy Shield share of a type; the client drops the fraction (0x282ad80)"
    return {"life": (total - shield, split), "energy_shield": (shield, split), "armour": (rnd(Fraction(row.armour * (v.armour or 100), 100)), why), "evasion": (rnd(Fraction(row.evasion * (v.evasion or 100), 100)), why),
            **{f: (x, "PoB rounds the base hit once per end; the client drops the fraction at every step (0x28297a0, 0x2829c60)") for f, x in late.items()}}


def compare(pob, eng, expected=()):
    """[(field, pob, engine, ok)] for the fields both sides hold. `expected`: see `known`."""
    expected = dict(expected)
    m, p = pob["minion"], pob["player"]
    mh = m.get("MainHand") or m  # a spell's hit is on the output itself
    rows = [("level", pob["level"], eng["level"], 0), ("life", m["Life"], eng["life"], 0), ("armour", m["Armour"], eng["armour"], 0),
            ("evasion", m["Evasion"], eng["evasion"], 0), ("energy_shield", m["EnergyShield"], eng["energy_shield"], 0),
            ("spirit", p.get("SpiritReserved"), eng["spirit"] or 0, 0)]
    for n in ("fire", "cold", "lightning", "chaos"):
        rows.append((f"{n}_resist", m[f"{n.capitalize()}Resist"], eng[f"{n}_resist"], 0))
    if "Duration" in p and eng["duration"] is not None:
        rows.append(("duration", p["Duration"], eng["duration"], Fraction(1, 10**6)))
    if "ActiveMinionLimit" in p and eng["limit"] is not None:
        rows.append(("limit", p["ActiveMinionLimit"], eng["limit"], 0))
    if "Speed" in mh and "speed" in eng:
        rows += [("speed", mh["Speed"], eng["speed"], Fraction(1, 10**5)), ("crit_pct", mh["CritChance"], eng["crit_pct"], Fraction(1, 10**6)),
                 ("crit_multiplier", mh["CritMultiplier"], eng["crit_multiplier"], Fraction(1, 10**6))]
        for t in ("physical", "fire", "cold", "lightning", "chaos"):
            k = t.capitalize()
            if mh.get(f"{k}EffMult") is not None:
                rows += [(f"{t}_min", Fraction(mh[f"{k}Min"]) / Fraction(mh[f"{k}EffMult"]).limit_denominator(1000), eng.get(f"{t}_min", 0), Fraction(1, 10**4)),
                         (f"{t}_max", Fraction(mh[f"{k}Max"]) / Fraction(mh[f"{k}EffMult"]).limit_denominator(1000), eng.get(f"{t}_max", 0), Fraction(1, 10**4))]
        rows.append(("average_hit", mh["AverageHit"], eng["average_hit"], Fraction(1, 10**3)))
    out = []
    for f, a, b, tol in rows:
        row = {"field": f, "pob": float(a) if a is not None else None, "engine": float(b), "ok": a is not None and close(a, b, tol)}
        if not row["ok"] and f in expected and a is not None and close(a, expected[f][0], tol):
            row["known_difference"] = expected[f][1]
        out.append(row)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob2-mcp", type=Path, required=True)
    ap.add_argument("--pob-root", type=Path, required=True)
    ap.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    args.out = args.out and args.out.resolve()  # the engine changes the working directory
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    data = minion_stats.load(snap, content_hash(snap))
    consts = client_constants.capture(args.install.resolve(), args.tools.resolve())
    rules = client_constants.load(consts, content_hash(consts))
    results = run_pob([variant(*s) for s in SCENARIOS], args.pob2_mcp, args.pob_root)
    rows, bad = [], 0
    for (name, level, mods), pob in zip(SCENARIOS, results):
        if "error" in pob:
            rows.append({"scenario": pob["name"], "error": pob["error"]})
            bad += 1
            continue
        e = pob["enemy"]
        enemy = Enemy(armour=int(e["armour"]), resistances=tuple((n, int(e[n])) for n in ("fire", "cold", "lightning", "chaos")))
        side = partial(engine_side, data, rules, name, level, mods, enemy)
        fields = compare(pob, side(), known(data, SKILLS[name][1], pob["level"], side))
        bad += sum(not f["ok"] and "known_difference" not in f for f in fields)
        rows.append({"scenario": pob["name"], "type": pob["type"], "fields": fields})
    report = {"schema": "check_minions_pob/1", "steam_build": snap["sources"]["steam_build"], "snapshot_sha256": content_hash(snap),
              "fields": sum(len(r.get("fields", ())) for r in rows), "mismatches": bad,
              "known_differences": sum("known_difference" in f for r in rows for f in r.get("fields", ())), "rows": rows}
    if args.out:
        args.out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"{report['fields']} fields, {bad} mismatches, {report['known_differences']} known differences")
    for r in rows:
        for f in r.get("fields", ()):
            if not f["ok"] and "known_difference" not in f:
                print(r["scenario"], f)
        if "error" in r:
            print(r["scenario"], r["error"])
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
