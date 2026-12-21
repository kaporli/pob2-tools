"""Dev-only oracle for leech, recovery on hit and regeneration (#354): the engine against PoB 0.26.0 (2e216b1, runs/p12-dev).

    python scripts/check_leech_pob.py --snapshot leech.json \
        [--pob-root <PoB checkout> --mcp <pob2-mcp checkout> --save-pob FILE | --pob-results FILE] [--json FILE]

PoB side: one spell (Fireball, level 20, with added physical damage so that leech has a damage to read) or one attack (Mace Strike,
level 20, a mace in Weapon 1) with the variant's mod lines on an amulet or on the mace, and the enemy pinned in the configuration. Engine
side: `combat.leech` fed with PoB's own hit (the normal and the critical hit damage by type after the enemy's mitigation, and the crit chance), the hit rate (hit chance x speed), the pools PoB reports and the leech snapshot. The oracle compares the leech and
regeneration layer, not the hit. Compared per row: the leech duration, instances, amount per hit, rate and instant share, the on hit gain
and rate, Life and Mana regeneration, the Energy Shield recharge and its delay. Rows with more than one leech instance at a time differ by
a rule the client does not state (PoB takes the strongest roll of the instances, the engine the average hit): they are listed as `differs`
and are not failures. PoB is a test oracle only and is run through the pob2-mcp engine class, never the MCP server. Restart after about
12 loads.
"""
import argparse
import json
import math
import sys
from pathlib import Path

from pob2opt.catalog import leech as catalog
from pob2opt.combat import leech as model

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ailments_pob as ap  # noqa: E402  (its PoB build document and helpers)

SPELL, ATTACK = ("Fireball", "FireballPlayer"), ("Mace Strike", "Melee1HMacePlayer")
CONFIG = {"enemyLevel": 82, "enemyIsBoss": "None", "enemyFireResist": 0, "enemyChaosResist": 0, "enemyPhysicalResist": 0}
SPELL_PHYS = "Adds 100 to 200 Physical Damage to Spells"
SPELL_LEECH = ("base_life_leech_from_all_spell_damage_permyriad", 100, "1% of Spell Damage Leeched as Life")
ATTACK_LEECH = ("base_life_leech_from_physical_attack_damage_permyriad", 500, "Leech 5% of Physical Attack Damage as Life")
# name: (skill, [(stat id, value, PoB line)] on the amulet, [(stat id, value, PoB line)] on the mace, config overrides, extra PoB lines on the amulet)
ROWS = {
    "spell_life_leech": (SPELL, [SPELL_LEECH], [], {}, [SPELL_PHYS]),
    "spell_leech_amount_increase": (SPELL, [SPELL_LEECH, ("base_life_leech_amount_+%", 20, "20% increased amount of Life Leeched")], [], {}, [SPELL_PHYS]),
    "spell_leech_faster": (SPELL, [SPELL_LEECH, ("base_life_leech_rate_+%", 25, "Leech Life 25% faster")], [], {}, [SPELL_PHYS]),
    "spell_leech_all_faster": (SPELL, [SPELL_LEECH, ("leech_rate_+%", 25, "Leech 25% faster")], [], {}, [SPELL_PHYS]),
    "spell_leech_instant_part": (SPELL, [SPELL_LEECH, ("leech_%_is_instant", 40, "40% of Leech is Instant")], [], {}, [SPELL_PHYS]),
    "spell_leech_damage_cap": (SPELL, [("base_life_leech_from_all_spell_damage_permyriad", 100, "1% of Spell Damage Leeched as Life")], [], {},
                               ["Adds 50000 to 60000 Physical Damage to Spells"]),
    "spell_leech_enemy_level_60": (SPELL, [SPELL_LEECH], [], {"enemyLevel": 60}, [SPELL_PHYS]),
    "spell_leech_enemy_level_30": (SPELL, [SPELL_LEECH], [], {"enemyLevel": 30}, [SPELL_PHYS]),
    "spell_life_on_hit": (SPELL, [("base_life_gained_on_spell_hit", 5, "Gain 5 Life per Enemy Hit with Spells")], [], {}, [SPELL_PHYS]),
    "attack_life_leech": (ATTACK, [ATTACK_LEECH], [], {}, []),
    "attack_local_life_leech": (ATTACK, [], [("local_life_leech_from_physical_damage_permyriad", 250, "Leeches 2.5% of Physical Damage as Life")], {}, []),
    "attack_amulet_and_local_leech": (ATTACK, [ATTACK_LEECH],
                                      [("local_life_leech_from_physical_damage_permyriad", 250, "Leeches 2.5% of Physical Damage as Life")], {}, []),
    "attack_local_instant": (ATTACK, [], [("local_life_leech_from_physical_damage_permyriad", 250, "Leeches 2.5% of Physical Damage as Life"),
                                          ("local_life_leech_is_instant", 1, "Life Leech from Hits with this Weapon is instant")], {}, []),
    "attack_mana_leech": (ATTACK, [("base_mana_leech_from_physical_attack_damage_permyriad", 500, "Leech 5% of Physical Attack Damage as Mana")], [], {}, []),
    "attack_mana_leech_amount_rate": (ATTACK, [("base_mana_leech_from_physical_attack_damage_permyriad", 500, "Leech 5% of Physical Attack Damage as Mana"),
                                               ("base_mana_leech_amount_+%", 30, "30% increased amount of Mana Leeched"),
                                               ("base_mana_leech_rate_+%", 20, "Leech Mana 20% faster")], [], {}, []),
    "attack_life_on_hit": (ATTACK, [("base_life_gain_per_target", 5, "Gain 5 Life per Enemy Hit with Attacks")], [], {}, []),
    "attack_local_life_on_hit": (ATTACK, [], [("local_life_gain_per_target", 5, "Grants 5 Life per Enemy Hit")], {}, []),
    "attack_mana_on_hit": (ATTACK, [("mana_gain_per_target", 4, "Gain 4 Mana per Enemy Hit with Attacks")], [], {}, []),
    "attack_leech_also_fire": (ATTACK, [ATTACK_LEECH, ("life_leech_also_recovers_based_on_fire_damage", 1, "Life Leech recovers based on your Fire damage as well as Physical damage")],
                               [], {}, ["Adds 10 to 20 Fire Damage to Attacks"]),
    "attack_leech_chaos_instead": (ATTACK, [ATTACK_LEECH, ("life_leech_recovers_based_on_your_chaos_damage_instead_of_physical_damage", 1,
                                                          "Life Leech recovers based on your Chaos damage instead of Physical damage")],
                                   [], {}, ["Adds 10 to 20 Chaos Damage to Attacks"]),
    "life_regeneration_increase": (SPELL, [("life_regeneration_rate_+%", 20, "20% increased Life Regeneration rate")], [], {}, []),
    "life_regeneration_flat_percent": (SPELL, [("base_life_regeneration_rate_per_minute", 300, "Regenerate 5 Life per second"),
                                               ("life_regeneration_rate_per_minute_%", 60, "Regenerate 1% of maximum Life per second")], [], {}, []),
    "life_recovery_rate": (SPELL, [("life_regeneration_rate_per_minute_%", 60, "Regenerate 1% of maximum Life per second"),
                                   ("life_recovery_rate_+%", 15, "15% increased Life Recovery rate")], [], {}, []),
    "mana_regeneration_increase": (SPELL, [("mana_regeneration_rate_+%", 30, "30% increased Mana Regeneration Rate")], [], {}, []),
    "mana_regeneration_flat": (SPELL, [("base_mana_regeneration_rate_per_minute", 120, "Regenerate 2 Mana per second")], [], {}, []),
    "es_recharge_rate": (SPELL, [("energy_shield_recharge_rate_+%", 20, "20% increased Energy Shield Recharge Rate")], [], {}, ["+300 to maximum Energy Shield"]),
    "es_recharge_faster_start": (SPELL, [("energy_shield_delay_-%", 25, "25% faster start of Energy Shield Recharge")], [], {}, ["+300 to maximum Energy Shield"]),
    "es_recharge_base": (SPELL, [], [], {}, ["+300 to maximum Energy Shield"]),
}
# Rows where the engine's stated choice gives a different number than PoB's.
DIFFERS = {"spell_leech_damage_cap": "PoB caps the lowest and the highest roll of the hit apart, where the type ratios differ (a 0.005 percent difference here); the engine caps the normal and the critical hit"}
OVERLAP = "more than one leech instance at a time: PoB takes the strongest roll of the instances, the engine the average hit (the client states no such rule)"
KEYS = ("Speed", "HitChance", "CritChance", "Life", "Mana", "EnergyShield", "LifeRegen", "ManaRegen", "EnergyShieldRecharge",
        "EnergyShieldRechargeDelay", "AverageDamage")
for _r in ("Life", "Mana", "EnergyShield"):
    KEYS += tuple(f"{_r}{k}" for k in ("LeechDuration", "LeechInstances", "LeechAmountTotal", "LeechRateTotal", "LeechInstantProportion",
                                       "LeechAmountPerHit", "OnHit", "OnHitRate"))
PROBE = ('local o = build.calcsTab.mainOutput; local h = o.MainHand or o; local t = {}; '
         'for _, k in ipairs{"Physical","Fire","Cold","Lightning","Chaos"} do t[k.."Hit"] = h[k.."HitAverage"] or 0; '
         't[k.."Crit"] = h[k.."CritAverage"] or 0 end; return t')


def pob_row(engine, skill, amulet, weapon, cfg, extra):
    doc = ap.base.DOC.replace('<SkillSet id="1"/>', '<SkillSet id="1">' + ap.GEM.format(n=skill[0], s=skill[1]) + "</SkillSet>")
    engine.call("load_build_xml", {"xml": doc.format(nodes=""), "name": "leech"})
    for name, value in {**CONFIG, **cfg}.items():
        engine.call("set_config", {"name": name, "value": value})
    if skill is ATTACK:
        engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Mace", "Marauding Mace", *[x[2] for x in weapon]]),
                                   "slot": "Weapon 1"})
    lines = [x[2] for x in amulet] + list(extra)
    if lines:
        engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Amulet", "Lapis Amulet", *lines]), "slot": "Amulet"})
    stats = engine.call("get_stats", {"all": True})
    out = {k: stats.get(k) for k in KEYS}
    out["types"] = engine.eval_lua(PROBE)
    return out


def pob_side(pob_root, mcp):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    out, engine, loads = {}, None, 0
    for name, (skill, amulet, weapon, cfg, extra) in ROWS.items():
        if engine is None or loads >= 12:
            engine, loads = Pob2Engine(pob_root), 0
        out[name] = pob_row(engine, skill, amulet, weapon, cfg, extra)
        loads += 1
    return out


def close(a, b):
    return abs(a - b) <= 1e-6 * max(abs(a), abs(b), 1e-300) or abs(a - b) <= 1e-9


def engine_side(snapshot, pob):
    rows = []
    for name, (skill, amulet, weapon, cfg, extra) in ROWS.items():
        p = pob[name]
        crit = (p["CritChance"] or 0) / 100
        t = p["types"]
        after = {k.lower(): t[k + "Hit"] for k in ("Physical", "Fire", "Cold", "Lightning", "Chaos")}
        crit_after = {k.lower(): t[k + "Crit"] for k in ("Physical", "Fire", "Cold", "Lightning", "Chaos")}
        scope = "attack" if skill is ATTACK else "spell"
        raw = [("item:Amulet:x", s, v) for s, v, _ in amulet] + [("item:Weapon 1:y", s, v) for s, v, _ in weapon]
        hit_rate = (p["HitChance"] or 100) / 100 * p["Speed"]
        pools = {"life": p["Life"], "mana": p["Mana"], "energy_shield": p["EnergyShield"]}
        scn = model.Scenario(enemy_level=cfg.get("enemyLevel", CONFIG["enemyLevel"]))
        rep = model.report(snapshot, raw, pools, after, hit_rate, crit, scope, 1, scn, crit_after=crit_after)
        ours, theirs, overlap = {}, {}, False
        for res, key in (("life", "Life"), ("mana", "Mana"), ("energy_shield", "EnergyShield")):
            lr = rep["leech"].get(res)
            if lr:
                share = lr["instant_share"]
                ours.update({f"{key}LeechDuration": lr["duration_s"], f"{key}LeechInstantProportion": share,
                             f"{key}LeechAmountTotal": lr["amount_per_hit"], f"{key}LeechRateTotal": lr["rate"],
                             f"{key}LeechInstances": lr["instances"]})
                theirs.update({k: p[k] for k in ours if k.startswith(key)})
                overlap = overlap or lr["instances"] > 1
            if rep["on_hit"][res]:
                ours[f"{key}OnHitRate"] = rep["on_hit"][res]
                theirs[f"{key}OnHitRate"] = p[f"{key}OnHitRate"]
        if name.startswith(("life_", "mana_", "es_")):
            regen = rep["regeneration"]
            ours.update({"LifeRegen": regen["life"]["per_second"], "ManaRegen": regen["mana"]["per_second"],
                         "EnergyShieldRecharge": regen["energy_shield"]["per_second"],
                         "EnergyShieldRechargeDelay": regen["energy_shield"]["delay_s"]})
            theirs.update({k: p[k] for k in ours if k in ("LifeRegen", "ManaRegen", "EnergyShieldRecharge", "EnergyShieldRechargeDelay")})
            if name.startswith(("life_", "mana_")):
                for k in ("EnergyShieldRecharge", "EnergyShieldRechargeDelay"):
                    ours.pop(k), theirs.pop(k)
            if name.startswith("es_"):
                for k in ("LifeRegen", "ManaRegen"):
                    ours.pop(k), theirs.pop(k)
        # PoB rounds Life and Mana regeneration to 0.1 and Energy Shield recharge to 0.1; the engine keeps the exact value.
        rounded = {k: math.floor(v * 10 + 0.5) / 10 for k, v in ours.items() if k in ("LifeRegen", "ManaRegen", "EnergyShieldRecharge")}
        agree = all(close(rounded.get(k, ours[k]), theirs[k]) for k in ours)
        differs = None
        if not agree:
            differs = OVERLAP if overlap else DIFFERS.get(name)
        rows.append({"row": name, "kind": scope, "engine": ours, "pob": theirs, "agree": agree, "differs": differs})
    return rows


def main(argv=None):
    ap_ = argparse.ArgumentParser(description=__doc__)
    ap_.add_argument("--snapshot", type=Path, required=True, help="catalog.leech/1 JSON")
    ap_.add_argument("--pob-root", default=str(Path(__file__).resolve().parents[2] / "p12-dev"))
    ap_.add_argument("--mcp", default=str(Path.home() / "PycharmProjects/pob2-mcp"))
    ap_.add_argument("--save-pob")
    ap_.add_argument("--pob-results")
    ap_.add_argument("--json")
    args = ap_.parse_args(argv)
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    rows = engine_side(snap, pob)
    unexplained = 0
    for r in rows:
        unexplained += (not r["agree"]) and not r["differs"]
        tag = "ok       " if r["agree"] else ("differs  " if r["differs"] else "MISMATCH ")
        print(tag, r["row"], {k: round(v, 6) for k, v in r["engine"].items()}, {k: round(v, 6) for k, v in r["pob"].items()}
              if not r["agree"] else "")
    print(f"{sum(r['agree'] for r in rows)} of {len(rows)} rows agree, {sum(1 for r in rows if r['differs'])} differ by a stated rule")
    if args.json:
        Path(args.json).write_text(json.dumps({"rows": rows, "snapshot": catalog.content_hash(snap)}, indent=1, sort_keys=True) + "\n",
                                   encoding="utf-8", newline="\n")
    return 1 if unexplained else 0


if __name__ == "__main__":
    sys.exit(main())
