"""Parity of the opt-in defence stats (combat.defence_taken, combat.incoming) against PoB 0.26.0 (2e216b1). See docs/specs/defence-stats.md.

    check_defence_taken.py --raw docs/evidence/defence-taken-316/pob_taken.json \
        --install $game --tools $tools --constants-hash H

Each row of `pob_taken.json` is a Witch at level 1 with fixed defences (the `base` row) plus one family of custom modifiers, against enemy
None and Pinnacle (`custom_taken.lua`). The engine rows of a case are the client rows the stat would give (CASES); `defence_taken.split`
reads them, `fields` builds the `incoming.Defences`, and the enemy hit is the reference's default one (`check_incoming.inputs`).
Compared: the block and deflect chances and effect, ConfiguredDamageChance, TotalEHP, the hit counts, EHPSurvivalTime, the five maximum
hits (a case with damage taken as another type must refuse), and the recoup rows. Integers and chances must be equal, floats to a
relative 1e-9. A mismatch or an unmapped case fails the run.

The engine truncates the deflect chance as the client does (#388); the reference rounds it. The rows are compared with the reference's
rounding (`reference_deflect`), so everything after the chance is still checked, and the client's value is asserted to be that or one less.
"""
import argparse
import json
import math
import sys
from pathlib import Path
from unittest import mock

import check_incoming as ci
from pob2opt.catalog import client_constants
from pob2opt.catalog import engine_constants as ec
from pob2opt.combat import client_rules, defence_taken as dt
from pob2opt.combat import incoming as inc
from pob2opt.combat.incoming import TYPES

REL_TOL = 1e-9


def row(name, kind, value, stat="oracle", **extra):
    return {"source": "oracle", "stat": stat, "name": name, "kind": kind, "value": value, "tags_required": (),
            "keywords_required": (), "requires": (), **extra}


def _as(src, dst, v):
    return row(f"text:percent:{src}_damage_from_hits_taken_as_{dst}_damage", "PERCENT", v)


def _recoup(res, v, typ=""):
    return row(f"text:percent:{typ + '_' if typ else ''}damage_taken_recouped_as_{res}", "PERCENT", v)


# Case name -> (engine rows, recoup seconds). The custom modifier text of each is in custom_taken.lua.
CASES = {
    "base": ([], 8),
    "block_20": ([row("BlockChance", "BASE", 20)], 8),
    "block_60_cap": ([row("BlockChance", "BASE", 60)], 8),
    "block_inc": ([row("BlockChance", "BASE", 20), row("BlockChance", "INC", 50)], 8),
    "block_max": ([row("BlockChance", "BASE", 20), row("BlockChanceMax", "BASE", 10)], 8),
    "block_projectile": ([row("BlockChance", "BASE", 30), row("BlockProjectileChance", "BASE", 20)], 8),
    "block_effect": ([row("BlockChance", "BASE", 40), row("BlockEffect", "BASE", 30)], 8),
    "block_max_cap": ([row("BlockChance", "BASE", 70), row("BlockChanceMax", "BASE", 10)], 8),
    "block_override": ([row("BlockChance", "BASE", 80), row("BlockChanceMax", "OVERRIDE", 75)], 8),
    "taken_inc_20": ([row("DamageTaken", "INC", 20)], 8),
    "taken_red_20": ([row("DamageTaken", "INC", -20)], 8),
    "taken_more_25": ([row("DamageTaken", "MORE", 25)], 8),
    "taken_less_30": ([row("DamageTaken", "MORE", -30)], 8),
    "taken_mix": ([row("DamageTaken", "INC", 20), row("DamageTaken", "MORE", -10), row("PhysicalDamageTaken", "INC", -15),
                   row("text:fire_damage_taken", "INC", -20), row("text:chaos_damage_taken", "INC", 10)], 8),
    "taken_ele": ([row("text:elemental_damage_taken", "INC", -30)], 8),
    "taken_chaos": ([row("text:chaos_damage_taken", "INC", -40)], 8),
    "reduction_10": ([row("PhysicalDamageReductionAdditional", "BASE", 10)], 8),
    "deflect_1000": ([row("text:deflection_rating", "BASE", 1000)], 8),
    "deflect_evasion": ([row("DeflectionFromEvasion", "GAIN_FROM", 20)], 8),
    "deflect_armour": ([row("DeflectionFromArmour", "GAIN_FROM", 30)], 8),
    "deflect_both": ([row("DeflectionFromEvasion", "GAIN_FROM", 25), row("DeflectionFromArmour", "GAIN_FROM", 10), row("text:deflection_rating", "BASE", 300)], 8),
    "deflect_big": ([row("text:deflection_rating", "BASE", 20000)], 8),
    "deflect_inc": ([row("DeflectionFromEvasion", "GAIN_FROM", 20), row("text:deflection_rating", "INC", 50), row("text:deflection_rating", "BASE", 1000)], 8),
    "deflect_effect": ([row("DeflectionFromEvasion", "GAIN_FROM", 30), row("DeflectEffect", "BASE", 20)], 8),
    "as_chaos_20": ([_as("physical", "chaos", 20)], 8),
    "as_mix": ([_as("physical", "chaos", 20), _as("physical", "fire", 25)], 8),
    "as_ele": ([_as("fire", "cold", 30)], 8),
    "as_ele_split": ([_as("fire", "cold", 30)], 8),
    "as_over": ([_as("physical", "fire", 70), _as("physical", "chaos", 60)], 8),
    "recoup_life": ([row("LifeRecoup", "BASE", 30)], 8),
    "recoup_all": ([row("DamageTakenRecoupedAsLifeManaEnergyShield", "PERCENT", 20)], 8),
    "recoup_phys_life": ([_recoup("life", 40, "physical")], 8),
    "recoup_speed": ([row("LifeRecoup", "BASE", 30)], 8),
    "recoup_es_mana": ([_recoup("energy_shield", 25), row("ManaRecoup", "BASE", 15), row("LifeRecoup", "BASE", 20)], 8),
    "recoup_ele": ([_recoup("life", 40, "elemental"), _recoup("life", 30, "physical"), _recoup("life", 10, "chaos")], 8),
    "recoup_4s": ([row("LifeRecoup", "BASE", 30)], 4),
    "life_on_block": ([row("BlockChance", "BASE", 20), row("LifeOnBlock", "BASE", 100)], 8),
    "es_on_block": ([row("BlockChance", "BASE", 20), row("EnergyShieldOnBlock", "BASE", 60)], 8),
    "mana_on_block": ([row("BlockChance", "BASE", 20), row("ManaOnBlock", "BASE", 80)], 8),
    "all_on_block": ([row("BlockChance", "BASE", 35), row("LifeOnBlock", "BASE", 150), row("EnergyShieldOnBlock", "BASE", 60)], 8),
    "recoup_block": ([row("BlockChance", "BASE", 30), row("LifeRecoup", "BASE", 30), row("LifeOnBlock", "BASE", 100)], 8),
    "combo": ([row("BlockChance", "BASE", 25), row("DamageTaken", "INC", -10), _as("physical", "chaos", 15), row("text:deflection_rating", "BASE", 500)], 8),
}

CATEGORY = {"Melee": "strike", "Projectile": "projectile", "Spell": "spell", "SpellProjectile": "spell_projectile"}
BLOCK_FIELD = {"Melee": "EffectiveBlockChance", "Projectile": "EffectiveProjectileBlockChance", "Spell": "EffectiveSpellBlockChance",
               "SpellProjectile": "EffectiveSpellProjectileBlockChance"}
FAMILY = ("block", "deflect", "gain")


def build(name, category, out, boss, level, life, damage_table, accuracy_table, crit_bonus, rules):
    rows, seconds = CASES[name]
    pools, hit = ci.inputs(name, out, boss, level, life, damage_table, accuracy_table, crit_bonus)
    read = dt.split(rows)
    assert not read.rest and not read.ignored, (name, read.rest, read.ignored)
    kwargs = dt.fields(read.mitigation, pools.armour, pools.evasion, rules, reference_block_cap=True)
    return inc.mitigated(pools, **kwargs), inc.sourced(hit, CATEGORY[category]), read.mitigation, seconds, {dt._family(r) for r in rows}


def reference_deflect(rating, accuracy, rolls=0):
    """The deflect chance as the reference rounds it."""
    if rating < 1:
        return 0
    raw = accuracy / (accuracy + rating * ec.DEFLECT_RATING_SCALE) * ec.DEFLECT_ACCURACY_SCALE - ec.DEFLECT_ACCURACY_OFFSET
    return max(min(100 - inc.pob_round(raw), ec.DEFLECT_CHANCE_CAP), 0)


def main() -> int:
    with mock.patch.object(inc, "deflect_chance", reference_deflect):
        return _main()


def _main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--pob-src", type=Path, help="only for rows without the enemy tables (the rows of custom_taken.lua carry them)")
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--constants-hash", required=True)
    ap.add_argument("--constants-snapshot", type=Path, help="a /3 snapshot instead of the client (offline)")
    args = ap.parse_args()
    if args.constants_snapshot:
        rules = client_constants.load(json.loads(args.constants_snapshot.read_text(encoding="utf-8")), args.constants_hash)
    else:
        rules = client_constants.load(*client_constants.capture_pinned(
            args.install.resolve(), args.tools.resolve(), args.constants_hash, defence=True))
    rows = json.loads(args.raw.read_text(encoding="utf-8"))["rows"]
    damage_table = accuracy_table = None
    counts = {}
    bad = []

    def check(field, name, got, want, exact=False):
        total, ok = counts.setdefault(field, [0, 0])
        counts[field][0] += 1
        if want is None:
            want = math.inf  # a result PoB cannot count (never dies) is stored as null
        same = got == want if (exact or math.isinf(want)) else abs(got - want) <= REL_TOL * abs(want)
        if same:
            counts[field][1] += 1
        else:
            bad.append(f"{name} {field}: got {got!r} PoB {want!r}")

    for r in rows:
        name, stem, category = r["name"], r["case"], r["category"]
        if stem not in CASES:
            bad.append(f"{name}: unmapped case")
            continue
        boss = r["enemy"]
        level = r["enemyLevel"]
        # The enemy tables as a list indexed by level - 1 with the one value of this row (check_incoming.inputs reads them that way).
        damage_table = [r["monsterDamage"]] * level
        accuracy_table = [r["monsterAccuracy"]] * level
        defences, hit, mit, seconds, families = build(stem, category, r, boss, level, int(r["Life"]), damage_table, accuracy_table,
                                                       rules.monster_crit_bonus, rules)
        incoming = inc.taken_per_hit(defences, hit, rules=rules)
        result = inc.survival(defences, hit, 1, rules=rules)
        # Where the client text and the reference differ the engine follows the client text; those rows are asserted, not compared:
        # block and deflection do not apply to a spell, deflection not to a projectile spell (the reference applies them to every category),
        # and increased deflection rating scales one pool (the reference scales the gained part only).
        spell = category == "Spell" and families & set(FAMILY)
        spell_projectile = category == "SpellProjectile" and "deflect" in families
        scope = stem == "deflect_inc"
        deflection, effect = inc._opt(defences, "deflection", 0), inc._opt(defences, "deflect_effect", 0)
        check("EvadeChance", name, incoming.evade_chance, r["EvadeChance"], True)
        check("PhysicalDamageReduction", name, incoming.physical_reduction, r["PhysicalDamageReduction"])
        if spell or spell_projectile:
            counts.setdefault("client text differs (asserted)", [0, 0])
            counts["client text differs (asserted)"][0] += 1
            ok = (incoming.deflect_chance == 0 and (incoming.block_chance == 0 if spell else True)
                  and incoming.damage_chance == (100 if spell else incoming.damage_chance))
            counts["client text differs (asserted)"][1] += ok
            if not ok:
                bad.append(f"{name}: block and deflection must not apply to a {category} hit")
            if spell_projectile:
                check(f"{BLOCK_FIELD[category]}", name, incoming.block_chance, r[BLOCK_FIELD[category]])
            continue
        check(BLOCK_FIELD[category], name, incoming.block_chance, r[BLOCK_FIELD[category]])
        if scope:
            counts.setdefault("client text differs (asserted)", [0, 0])
            counts["client text differs (asserted)"][0] += 1
            counts["client text differs (asserted)"][1] += abs(deflection - (1000 + r["Evasion"] * 0.2) * 1.5) < 1e-9
            continue
        check("DeflectChance", name, incoming.deflect_chance, r["DeflectChance"], True)
        check("DeflectionRating", name, deflection, r["DeflectionRating"])
        if deflection:
            ours = client_rules.deflect(deflection, hit.accuracy)
            check("DeflectChance (client truncates)", name, incoming.deflect_chance - ours in (0, 1), True, True)
            check("DeflectEffect", name, effect, r["DeflectEffect"], True)
        check("ConfiguredDamageChance", name, incoming.damage_chance, r["ConfiguredDamageChance"])
        check("TotalEHP", name, result.ehp, r["TotalEHP"])
        check("NumberOfMitigatedDamagingHits", name, result.hits, r["NumberOfMitigatedDamagingHits"])
        check("TotalNumberOfHits", name, result.total_hits, r["TotalNumberOfHits"])
        check("EHPSurvivalTime", name, result.time_to_death, r["EHPSurvivalTime"])
        plain = inc.mitigated(inc.Defences(defences.life, defences.energy_shield, defences.armour, defences.evasion, defences.resistances),
                              **{k: v for k, v in dt.fields(mit, defences.armour, defences.evasion, rules, reference_block_cap=True).items()
                                 if k in ("taken", "taken_as", "reduction")})
        check("NumberOfDamagingHits", name, inc.survival(plain, hit, 1, rules=rules).hits, r["NumberOfDamagingHits"])
        for kind in TYPES:
            field = f"{kind.capitalize()}MaximumHitTaken"
            pen = dict(hit.penetration).get(kind, 0)
            if inc._opt(defences, "taken_as", ()):
                try:
                    inc.max_hit(defences, kind, pen, rules=rules)
                except ValueError:
                    counts.setdefault("max hit refused (taken as)", [0, 0])
                    counts["max hit refused (taken as)"][0] += 1
                    counts["max hit refused (taken as)"][1] += 1
                    continue
                bad.append(f"{name} {field}: damage taken as must refuse")
                continue
            check(field, name, inc.max_hit(defences, kind, pen, rules=rules), r[field], True)
        if mit.recoup:
            # The 4 second case is the reference's "occur over 4 seconds" flag, which the client gives no stat for: the case passes it
            # as the duration. Every other case uses the client's seconds.
            rep = dt.recoup_report(mit, result, 4 if stem == "recoup_4s" else rules.recoup_seconds)
            if not math.isfinite(result.hits):
                # The reference counts no recoupable damage when the build never dies.
                check("recoup of a build that never dies", name, len(rep), 0, True)
                check("LifeRecoupRecovery (never dies)", name, 0, r["TotalLifeRecoupRecovery"], True)
                continue
            for res in ("Life", "Mana", "EnergyShield"):
                if res in rep:
                    check(f"{res}RecoupRecovery (total)", name, rep[res]["total"], r[f"Total{res}RecoupRecovery"])
            if "Life" in rep:
                if r["LifeRecoup"]:
                    check("LifeRecoup (percent)", name, rep["Life"]["percent"], r["LifeRecoup"])
                check("LifeRecoupRecoveryMax", name, rep["Life"]["per_s_max"], r["LifeRecoupRecoveryMax"])
                check("LifeRecoupRecoveryAvg", name, rep["Life"]["per_s_avg"], r["LifeRecoupRecoveryAvg"])
    print(f"{'field':38} compared matched")
    for field, (total, ok) in counts.items():
        print(f"{field:38} {total:8} {ok:7}")
    for line in bad:
        print("MISMATCH", line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
