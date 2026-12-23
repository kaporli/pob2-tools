"""Dev run of the opt-in resources score (#375) on the real client snapshots.

    python scripts/check_resources.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

Synthetic level 90 builds with a plain weapon and no tree: which spenders and consumers the hit model scores, then one row per rule (the
Combo supports, Glory from each event model, how often a banner can be placed, Infusion sources, inhibitor supports, Darkness). Every snapshot is pinned (`HASHES`).
Takes several minutes.
"""
import argparse
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.combat import enemy_presets, resources as res  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402
from pob2opt.evaluation.resource_score import glory_rate  # noqa: E402

# Steam build 27491293
HASHES = {**ref.HASHES, "damage": ref.V4_HASHES["damage"], "passives": ref.V4_HASHES["passives"],
          "ailments": "91f155cc4b0f366c4f5d19f6ba0bc4d82502c7e9ab593ed8514a579dcef34edc",
          "stun": "32ac52414240e4d5fd4a1741a04ec6979ab4cd3bed1fb26ee59da5cf5003e469",
          "elemental": "bc25ae4f59390f9e0a8a786a3c054da976bb7e876f775fd2f4b6153803b1eca3",
          "charges": ref.CHARGES_HASH,
          "durations": "6b9afab3b4e75339853d8df3ebf4dc25a4f4940c69b6c148511660536aae613b",
          "uptime": "f2cc9b11c4191e4374695c071c02b0b481af7498ede64479f7da14f74e756f7f",
          "conditions": "19b5090ca82f21d4b37c4233ec79114c228f6d47c6bc9034cd19ce144e9cc9f5",
          "darkness": "a5de946bc3d6b71db6a2d3ee851a2e83f6bb7cb588c3f600ee60ec20605a2360",
          "buffs": "635f993d59f4eff61b729397ee4a521e2b8c1ea50c53a88ce0acb73a7f7d62d8",
          "resources": "36fb232b70e511620087474d40968f0b2e2317e1407abd36de20e026242c49e6"}
ENEMY_LEVEL = 82
RING, BODY = "Metadata/Items/Rings/FourRing1", "Metadata/Items/Armours/BodyArmours/FourBodyStr1"
STAFF, MACE, SWORD, SPEAR = "Warstaff", "Two Hand Mace", "Two Hand Sword", "Spear"
STRIKE, MACE_STRIKE, SPELL = ("MeleeQuarterstaffPlayer", STAFF), ("Melee2HMacePlayer", MACE), ("ArcPlayer", None)
SPENDERS = (("AncestralCryPlayer", MACE_STRIKE), ("ApocalypsePlayer", SPELL), ("HammerOfTheGodsPlayer", MACE_STRIKE),
            ("RainOfSteelPlayer", ("Melee2HSwordPlayer", SWORD)), ("SandblastPlayer", ("Melee2HSwordPlayer", SWORD)),
            ("ShockAndAwePlayer", SPELL), ("SkyfallPlayer", SPELL), ("SpearOfSolarisPlayer", ("MeleeSpearPlayer", SPEAR)),
            ("StarbornOnslaughtPlayer", ("MeleeSpearPlayer", SPEAR)), ("MountedChargePlayer", ("SpearThrowPlayer", SPEAR)),
            ("TempestBellPlayer", STRIKE), ("WalkingCalamityPlayer", MACE_STRIKE), ("EclipsePlayer", STRIKE),
            ("ArchonOfChayulaPlayer", STRIKE), ("NightmarePlayer", SPELL))
FINISHER = (("SupportComboFinisherPlayer", 1),)
SOURCES = (res.Source("OrbOfStormsPlayer", 20, "lightning"), res.Source("SnapPlayer", 20, "fire", 0.1),
           res.Source("FrostBombPlayer", 20, "cold"))
SIPHON, VERISIUM = res.Source("SiphonElementsPlayer", 20, "lightning"), res.Source("PoweredByVerisiumPlayer", 20, "verisium")
# 1 Glory a second: a use every 20 s, with events that do not line up with it
HAMMER = {"resource": "glory", "spender": res.Use("HammerOfTheGodsPlayer", 20), "events": {"heavy_stun": 0}, "stats": (("declared", res.PER_2S[0], 2),)}
BANNER = {"resource": "glory", "spender": res.Use("WarBannerPlayer", 20), "events": {"attack_hit": 0.3}}
COMBO = {"resource": "combo", "spender": res.Use("SunderPlayer", 20, FINISHER)}
INFUSION = {"resource": "infusion", "sources": SOURCES[:1]}
SLOW = {"resource": "infusion", "sources": (res.Source("OrbOfStormsPlayer", 20, "lightning", 0.1),)}
BURST = {"resource": "infusion", "sources": (res.Source("SiphonElementsPlayer", 20, "fire"),), "events": {"ignite": 20, "freeze": 0, "shock": 0}}
FULL = {"resource": "infusion", "sources": (VERISIUM, *SOURCES)}
DARKNESS = {"resource": "darkness", "events": {"darkness_gained": 1}}
# {stat: (main skill, scenario)}: the run in which the stat is switched on by a client passive or mod that has it (`carrier`)
TOGGLES = {
    "gain_X_glory_when_an_enemy_is_killed": (MACE_STRIKE, {**HAMMER, "events": {"heavy_stun": 0, "kill": 0.5}}),
    "gain_X_glory_when_hit_by_an_enemy": (MACE_STRIKE, HAMMER),
    "active_skill_generates_X_glory_per_boosted_skill_use": (MACE_STRIKE, {**HAMMER, "events": {"heavy_stun": 0, "boosted_use": 0.2}}),
    "glory_skills_generate_X_glory_when_you_warcry": (MACE_STRIKE, {**HAMMER, "events": {"heavy_stun": 0, "warcry": 0.1}}),
    **{s: (MACE_STRIKE, HAMMER) for s in (*res.PER_2S, *res.GENERATION, res.GENERATION_BODY, res.KEEP_GLORY, res.RETAIN_GLORY,
                                          res.ATTACK_PER_GLORY)},
    res.PER_2S_PRESENCE: (MACE_STRIKE, {**HAMMER, "rares_in_presence": 1}),
    res.PER_S_FLASK: (MACE_STRIKE, {**HAMMER, "events": {"heavy_stun": 0, "use_life_flask": 0.2}}),
    res.DOUBLE_GLORY: (MACE_STRIKE, {**HAMMER, "events": {"heavy_stun": 0.08}}), 
    res.PEN_PER_GLORY: (SPELL, {**HAMMER, "spender": res.Use("ApocalypsePlayer", 20), "events": {"elemental_hit": 1}}),
    **{s: (MACE_STRIKE, BANNER) for s in (res.PER_S_BANNER, res.GENERATION_BANNER, res.EXPIRY_GLORY)},
    **{s: (MACE_STRIKE, COMBO) for s in (res.COMBO_CHANCE, res.COMBO_EXTRA, res.COMBO_INC, res.COMBO_INC_CAPPED)},
    res.COMBO_FALLOFF: (("BoneshatterPlayer", MACE), COMBO), res.COMBO_ANY_HIT: (("RollingSlamPlayer", MACE, 2), COMBO),
    res.COMBO_SHARE: (MACE_STRIKE, {**COMBO, "other_weapon_set": True}),
    # random pickups, so that some wait for a use
    **{s: (("FirestormPlayer", None), BURST) for s in (res.MAX_INFUSION["fire"], res.MAX_INFUSION_ALL, res.INFUSION_DURATION)},
    res.MAX_INFUSION["lightning"]: (SPELL, FULL), res.MAX_INFUSION["cold"]: (SPELL, FULL),
    **{s: (SPELL, SLOW) for s in (res.KEEP_INFUSION, res.SPELL_CONSUMED, res.MORE_REMNANTS, res.DUPLICATE_REMNANT, res.REAPPEAR_REMNANT,
                                  res.SAME_INFUSION, res.VERISIUM_EVERY)},
    res.KEEP_INFUSION_ARCHON: (SPELL, {**SLOW, "lost_archon_uptime": 0.5}),
    res.OTHER_INFUSION: (SPELL, {**INFUSION, "sources": SOURCES[1:2]}),
    res.MANA_FLASK_INFUSION: (SPELL, {**SLOW, "events": {"use_mana_flask": 0.2}}),
    "fire_damage_+%_if_fire_infusion_collected_last_8_seconds": (("FlameWallPlayer", None), {**INFUSION, "sources": SOURCES[1:2]}),
    "cold_damage_+%_cold_infusion_collected_last_8_seconds": (("IceNovaPlayer", None), {**INFUSION, "sources": SOURCES[2:]}),
    "lightning_damage_+%_if_lightning_infusion_collected_last_8_seconds": (SPELL, SLOW),
    res.MAX_DARKNESS: (STRIKE, {**DARKNESS, "events": {"darkness_gained": 100}}),
    **{s: (STRIKE, DARKNESS) for s in (res.DARKNESS_REGEN, res.DARKNESS_COUNT[0])},
    res.DARKNESS_ON_STEALTH: (STRIKE, {**DARKNESS, "events": {"darkness_gained": 1, "enter_stealth": 0.1}}),
    res.CHAOS_PER_DARKNESS: (("HandOfChayulaPlayer", STAFF), DARKNESS)}
# {name: (main skill, scenario without, what the second run changes)}: supports and skills that have a stat of their own
OTHER = {
    "support ComboFinisher": (MACE_STRIKE, None, COMBO),
    "support ComboFinisherTwo": (MACE_STRIKE, None, {**COMBO, "spender": res.Use("SunderPlayer", 20, (("SupportComboFinisherPlayerTwo", 1),))}),
    "support Culmination": (MACE_STRIKE, None, {**COMBO, "spender": res.Use("SunderPlayer", 20, (("SupportCulminationPlayer", 1),))}),
    "support CulminationTwo": (MACE_STRIKE, None, {**COMBO, "spender": res.Use("SunderPlayer", 20, (("SupportCulminationPlayerTwo", 1),))}),
    "support PracticedCombo": (MACE_STRIKE, COMBO, {"supports": (("SupportPracticedComboPlayer", 1),)}),
    "support DelayedGratification": (MACE_STRIKE, HAMMER, {"spender": res.Use("HammerOfTheGodsPlayer", 20, (("SupportDelayedGratificationPlayer", 1),))}),
    "support GloryOnKill": (MACE_STRIKE, {**HAMMER, "events": {"heavy_stun": 0, "kill": 0.5}},
                            {"spender": res.Use("HammerOfTheGodsPlayer", 20, (("SupportGloryOnKillPlayer", 1),))}),
    "support Flow": (("WhirlingAssaultPlayer", STAFF), {"resource": "combo", "spender": res.Use("TempestBellPlayer", 20)},
                     {"spender": res.Use("TempestBellPlayer", 20, (("SupportFlowPlayer", 1),))}),
    "support GarukhansResolve": (MACE_STRIKE, None, {**COMBO, "spender": res.Use("SunderPlayer", 20, (("SupportGarukhansResolvePlayer", 1),))}),
    "support DarkTorture": (STRIKE, DARKNESS, {"supports": (("SupportDarkTorturePlayer", 1),)}),
    "support MeginordsPride": (MACE_STRIKE, None, {**HAMMER, "spender": res.Use("SunderPlayer", 20, (("SupportMeginordsPridePlayer", 1),))}),
    "support ZerphisLegacy": (MACE_STRIKE, None, {**HAMMER, "events": {"life_spent": 100},
                                                  "spender": res.Use("SunderPlayer", 20, (("SupportZerphisLegacyPlayer", 1),))}),
    "support DaressosPassion": (MACE_STRIKE, BANNER, {"spender": res.Use("WarBannerPlayer", 20, (("SupportDaressosPassionPlayer", 1),))}),
    "support AdditionalRemnant": (SPELL, SLOW, {"sources": (res.Source("OrbOfStormsPlayer", 20, "lightning", 0.1, (("SupportAdditionalRemnantPlayer", 1),)),)}),
    "support InfusionInhibition": (SPELL, SLOW, {"supports": (("SupportInfusionInhibitionPlayer", 1),)}),
    "support FireInhibition": (SPELL, {**INFUSION, "sources": SOURCES[1:2]}, {"supports": (("SupportFireInhibitionPlayer", 1),)}),
    "support ColdInhibition": (SPELL, {**INFUSION, "sources": SOURCES[2:]}, {"supports": (("SupportColdInhibitionPlayer", 1),)}),
    "support LightningInhibition": (("FireballPlayer", None), INFUSION, {"supports": (("SupportLightningInhibitionPlayer", 1),)}),
    **{f"cannot consume {t}": (("FirestormPlayer", None), {"resource": "infusion", "sources": SOURCES},
                               {"supports": ((f"Support{t.title()}InhibitionPlayer", 1),)}) for t in res.TYPES},
    **{f"event {event} {skill}": (main, {"resource": "glory", "spender": res.Use(skill, 20), "events": {event: 0}, "always_spend": True}, {"events": {event: rate}})
       for event, rate, skill, main in (("heavy_stun", 0.05, "HammerOfTheGodsPlayer", MACE_STRIKE), ("attack_hit", 0.3, "WarBannerPlayer", MACE_STRIKE),
                                        ("chaos_hit", 0.3, "ArchonOfChayulaPlayer", STRIKE), ("elemental_hit", 0.3, "ApocalypsePlayer", SPELL),
                                        ("ignite", 0.3, "AncestralCryPlayer", MACE_STRIKE), ("shock", 0.3, "ShockAndAwePlayer", SPELL))},
    "skill SiphonElements": (SPELL, SLOW, {"sources": (SLOW["sources"][0], SIPHON), "events": {"shock": 2}}),
    "skill PoweredByVerisium": (SPELL, SLOW, {"sources": (SLOW["sources"][0], VERISIUM)}),
    "skill GrimBargain": (STRIKE, DARKNESS, {"persistent": (("GrimBargainPlayer", 20),)}),
}


BODY_NODE = 16276  # its Glory generation comes from the body armour worn


def carrier(scorer, stat):
    """("node", id) or ("mod", id, values): the passive, else the mod, that has the stat and the fewest others."""
    nodes = sorted((len(n["stats"]), k) for k, n in scorer.passives.items() if any(s == stat for s, _ in n.get("stats", ())))
    if nodes:
        return "node", nodes[0][1]
    mods = sorted((len(m["stats"]), k) for k, m in scorer.gear.items() if any(s == stat for s, _ in m.get("stats", ())))
    return ("mod", mods[0][1], [r[1] for _, r in scorer.gear[mods[0][1]]["stats"]]) if mods else None


def run(scorer, enemy):
    """{row: result} of the runs. A refused row holds its reasons."""
    bases = {}
    for key, w in scorer.replay._weapons.items():
        bases.setdefault(w["class_id"], key[0])
    rows = {}

    def score(main, scenario, on=None):
        skill, weapon, part = (*main, 1)[:3]
        items = [{"slot": "Weapon 1", "base_id": bases[weapon], "mods": []}] if weapon else []
        nodes = ()
        if on == ("node", BODY_NODE):
            items.append({"slot": "Body Armour", "base_id": BODY, "mods": []})
        if on and on[0] == "node":
            nodes = (on[1],)
        elif on:
            items.append({"slot": "Ring 1", "base_id": RING, "mods": [{"mod_id": on[1], "values": on[2]}]})
        build = cs.Build("Monk", 90, skill, 20, items=tuple(items), nodes=nodes, part=part, rewards=None)
        scenario = res.Scenario(enemy_level=ENEMY_LEVEL, **scenario)
        if scenario.spender and scenario.spender.skill in res.BANNERS:
            got = glory_rate(scorer, build, enemy, scenario)  # a banner's row: placements per second, no dps
            return {"status": "rate", "reasons": [], "uses_per_s": round(got["uses_per_s"], 6), "consumed": sorted({r[1] for r in got["consumed"]})}
        out = scorer.score_resources(build, enemy, scenario)
        return {"status": out.status, "reasons": list(out.reasons), "dps": None if out.dps is None else round(float(out.dps), 4),
                "main_dps": None if out.dps is None else round(float(out.report["main_dps"]), 4),
                "consumed": sorted({stat for _, stat, _ in out.consumed}), "ranked": out.ranked,
                **({"uses_per_s": round(out.report["uses_per_s"], 6)} if "uses_per_s" in out.report else {})}

    def result(row):
        return row.get("dps", row.get("uses_per_s"))

    for skill, main in SPENDERS:
        kind = "combo" if skill == "TempestBellPlayer" else "glory"
        rows[f"spender {skill}"] = score(main, {"resource": kind, "spender": res.Use(skill, 20), "always_spend": True,
                                                "stats": (("declared", res.PER_2S[0], 10),)})
    for skill in res.BANNERS:
        rows[f"banner {skill}"] = score(MACE_STRIKE, {**BANNER, "spender": res.Use(skill, 20)})
    for skill in sorted(scorer.resources["skills"]):
        if "ConsumesInfusion" in scorer.resources["skills"][skill]["types"]:
            rows[f"consumer {skill}"] = score((skill, None), {"resource": "infusion", "sources": SOURCES})
    for stat, (main, scenario) in TOGGLES.items():
        on = carrier(scorer, stat)
        rows[f"stat {stat}"] = {"carrier": None if on is None else on[1], "without": result(score(main, scenario)),
                                **score(main, scenario, on)}
    for name, (main, scenario, change) in OTHER.items():
        rows[name] = {"without": None if scenario is None else result(score(main, scenario)), **score(main, {**(scenario or {}), **change})}
    return rows


def scorer_and_enemy(install, tools):
    scorer = cs.from_client(install, tools, HASHES, supports="v4", passives="v4", round3=True)
    return scorer, enemy_of(scorer)


def enemy_of(scorer):
    """The natural level 82 monster with 50% elemental resistances (penetration needs some)."""
    enemy = cs.profile(enemy_presets.natural(scorer.monsters, scorer.rules, ENEMY_LEVEL),
                       {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    return replace(enemy, enemy=replace(enemy.enemy, resistances=(("fire", 50), ("cold", 50), ("lightning", 50))))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args(argv)
    scorer, enemy = scorer_and_enemy(args.install.resolve(), args.tools.resolve())
    out = {"hashes": {k: HASHES[k] for k in sorted(HASHES)}, "enemy_level": ENEMY_LEVEL, "rows": run(scorer, enemy)}
    args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
